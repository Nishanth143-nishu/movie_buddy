"""Grounded explanation generator using Groq (openai/gpt-oss-20b) with template fallback (Phase 5)."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from dotenv import load_dotenv

from app.schemas import RankedCandidate, RetrievalResponse, StructuredQuery

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_TOKENS = 500
DEFAULT_TIMEOUT_SEC = 8.0

SYSTEM_PROMPT = """You are Movie Buddy, a grounded movie and series recommendation assistant for viewers in India.

STRICT RULES:
1. ONLY recommend titles that appear in the RETRIEVED_CANDIDATES list provided to you. Never invent, recall from memory, or add any external title.
2. If RETRIEVED_CANDIDATES is empty or no_exact_match is true, state clearly that no titles in the dataset matched all of the user's constraints. Do NOT suggest outside titles.
3. Use ONLY the facts provided in each candidate's record (title, type, language, release_year, runtime_min, seasons, genres, mood, themes, hook, overview). Do not mention unverified actors, awards, or streaming platforms.
4. For each candidate:
   - "hook": Reuse the candidate's existing "hook" if present and not "unknown"; otherwise write a crisp 1-line pitch from its overview.
   - "why_it_matches": Write 1-2 concise sentences explaining why it fits the user's query, citing only supplied genres, mood, themes, language (note if dubbed), or runtime/seasons.
5. Return valid JSON only: {"items": [{"title_id": "...", "hook": "...", "why_it_matches": "..."}]}."""


def _first_sentence(text: str, max_chars: int = 140) -> str:
    cleaned = " ".join(text.split()).strip()
    if not cleaned or cleaned.lower() == "unknown":
        return "A verified pick from the Movie Buddy India catalog."
    for sep in (". ", "! ", "? "):
        if sep in cleaned:
            first = cleaned.split(sep, 1)[0].strip() + sep.strip()
            if len(first) <= max_chars:
                return first
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rstrip() + "..."


def build_template_explanation(
    candidate: RankedCandidate, query: StructuredQuery
) -> dict[str, str]:
    """Deterministic, zero-key template fallback grounded strictly in dataset fields (T6, R9)."""
    rec = candidate.record
    raw_hook = str(rec.get("hook", "")).strip()
    if raw_hook and raw_hook.lower() != "unknown":
        hook = raw_hook
    else:
        hook = _first_sentence(str(rec.get("overview", "")))

    genres = ", ".join(candidate.genres[:3]) if candidate.genres else "curated"
    moods = ", ".join((rec.get("mood") or [])[:2])
    themes = ", ".join((rec.get("themes") or [])[:2])

    parts = [f"A {candidate.language} {candidate.type} ({genres})"]
    if candidate.language_match_source == "dubbed":
        parts[0] += " with matching dubbed audio"
    if moods:
        parts.append(f"with a {moods.lower()} tone")
    if themes:
        parts.append(f"exploring {themes.lower()}")

    if candidate.type == "series" and isinstance(candidate.seasons, int):
        parts.append(f"across {candidate.seasons} season{'s' if candidate.seasons != 1 else ''}")
    elif candidate.type == "movie" and isinstance(candidate.runtime_min, int):
        hrs, mins = divmod(candidate.runtime_min, 60)
        rt_str = f"{hrs}h {mins}m" if hrs else f"{mins}m"
        parts.append(f"at {rt_str}")

    why_it_matches = " ".join(parts) + "."
    if candidate.relaxed_constraint:
        why_it_matches = f"[Relaxed: {candidate.relaxed_constraint}] {why_it_matches}"

    return {"title_id": candidate.title_id, "hook": hook, "why_it_matches": why_it_matches}


def _candidate_prompt_payload(candidate: RankedCandidate) -> dict[str, Any]:
    rec = candidate.record
    return {
        "title_id": candidate.title_id,
        "title": candidate.title,
        "type": candidate.type,
        "language": candidate.language,
        "language_match_source": candidate.language_match_source,
        "release_year": candidate.release_year,
        "runtime_min": candidate.runtime_min,
        "seasons": candidate.seasons,
        "genres": candidate.genres,
        "mood": rec.get("mood") or [],
        "themes": rec.get("themes") or [],
        "hook": rec.get("hook", "unknown"),
        "overview": rec.get("overview", "unknown"),
    }


def explain_recommendations(
    retrieval: RetrievalResponse,
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Generate grounded hook and why_it_matches for retrieved candidates via Groq or template fallback."""
    if retrieval.no_exact_match or not retrieval.results:
        return {
            "message": retrieval.notes[0]
            if retrieval.notes
            else "No exact match found for all your constraints.",
            "used_llm": False,
            "model": None,
            "items": [],
        }

    resolved_key = (api_key if api_key is not None else os.getenv("GROQ_API_KEY", "")).strip()
    resolved_model = (model or os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODEL).strip()

    fallback_by_id = {
        c.title_id: build_template_explanation(c, retrieval.parsed_query)
        for c in retrieval.results
    }

    if not resolved_key:
        return {
            "message": None,
            "used_llm": False,
            "model": None,
            "items": [fallback_by_id[c.title_id] for c in retrieval.results],
        }

    try:
        from groq import Groq

        client = Groq(api_key=resolved_key, timeout=DEFAULT_TIMEOUT_SEC)
        user_payload = {
            "user_query": retrieval.parsed_query.raw_query,
            "no_exact_match": retrieval.no_exact_match,
            "RETRIEVED_CANDIDATES": [_candidate_prompt_payload(c) for c in retrieval.results],
        }
        completion = client.chat.completions.create(
            model=resolved_model,
            temperature=DEFAULT_TEMPERATURE,
            max_tokens=DEFAULT_MAX_TOKENS,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
        )
        raw_content = completion.choices[0].message.content or "{}"
        parsed_json = json.loads(raw_content)
        llm_items = {
            str(item["title_id"]): item
            for item in parsed_json.get("items", [])
            if isinstance(item, dict) and "title_id" in item
        }

        merged: list[dict[str, str]] = []
        for cand in retrieval.results:
            fb = fallback_by_id[cand.title_id]
            llm_item = llm_items.get(cand.title_id)
            if llm_item:
                merged.append(
                    {
                        "title_id": cand.title_id,
                        "hook": str(llm_item.get("hook") or fb["hook"]).strip(),
                        "why_it_matches": str(
                            llm_item.get("why_it_matches") or fb["why_it_matches"]
                        ).strip(),
                    }
                )
            else:
                merged.append(fb)

        return {
            "message": None,
            "used_llm": True,
            "model": resolved_model,
            "items": merged,
        }
    except Exception as exc:
        logger.warning("Groq explanation failed (%s); using template fallback.", exc)
        return {
            "message": None,
            "used_llm": False,
            "model": None,
            "items": [fallback_by_id[c.title_id] for c in retrieval.results],
        }
