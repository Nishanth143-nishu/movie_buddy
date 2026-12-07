"""Soft vibe ranker, diversity pass, and Phase 4 retrieval orchestrator (R3, R7, R8)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.filters import apply_hard_filters, build_chroma_where
from app.indexer import (
    COLLECTION_NAME,
    DEFAULT_CATALOG_PATH,
    DEFAULT_CHROMA_DIR,
    TfidfFallbackIndex,
    search_chroma,
)
from app.query_parser import parse_query
from app.schemas import RankedCandidate, RetrievalResponse, StructuredQuery


@lru_cache(maxsize=1)
def load_catalog(catalog_path: str = str(DEFAULT_CATALOG_PATH)) -> list[dict[str, Any]]:
    """Load normalized catalog.json once into memory."""
    return json.loads(Path(catalog_path).read_text(encoding="utf-8"))


def _score_and_diversify(
    survivors: list[tuple[dict[str, Any], str]],
    vibe_scores: dict[str, float],
    query: StructuredQuery,
    relaxed_label: str | None = None,
    top_k: int = 5,
) -> list[RankedCandidate]:
    scored: list[RankedCandidate] = []
    for rec, lang_src in survivors:
        tid = str(rec["title_id"])
        vibe = vibe_scores.get(tid, 0.0)
        rating_val = rec.get("rating")
        rating_boost = (float(rating_val) / 10.0) * 0.15 if isinstance(rating_val, (int, float)) else 0.0
        final = round(vibe + rating_boost, 4)

        scored.append(
            RankedCandidate(
                title_id=tid,
                title=str(rec.get("title", "unknown")),
                type=str(rec.get("type", "unknown")),
                language=str(rec.get("language", "unknown")),
                release_year=rec.get("release_year", "unknown"),
                runtime_min=rec.get("runtime_min", "unknown"),
                seasons=rec.get("seasons"),
                rating=rec.get("rating", "unknown"),
                genres=list(rec.get("genres") or []),
                vibe_score=round(vibe, 4),
                final_score=final,
                language_match_source=lang_src,
                relaxed_constraint=relaxed_label,
                record=rec,
            )
        )

    scored.sort(key=lambda c: (-c.final_score, c.title_id))

    # Light diversity pass: spread across requested languages when multiple languages asked
    if len(query.languages) > 1 and len(scored) > top_k:
        selected: list[RankedCandidate] = []
        seen_ids: set[str] = set()
        for lang in query.languages:
            for cand in scored:
                if cand.language == lang and cand.title_id not in seen_ids:
                    selected.append(cand)
                    seen_ids.add(cand.title_id)
                    break
        for cand in scored:
            if len(selected) >= top_k:
                break
            if cand.title_id not in seen_ids:
                selected.append(cand)
                seen_ids.add(cand.title_id)
        return selected[:top_k]

    return scored[:top_k]


def retrieve(
    raw_query: str,
    session_id: str | None = None,
    top_k: int = 5,
    use_chroma: bool = True,
) -> RetrievalResponse:
    """Run Phase 4 retrieval: rule-based parse -> ChromaDB pre-filter -> exact filter -> rank (<=5)."""
    cap = min(top_k, 5)  # R3 invariant
    parsed = parse_query(raw_query, session_id=session_id)

    if parsed.is_off_topic:
        return RetrievalResponse(
            parsed_query=parsed,
            results=[],
            no_exact_match=False,
            notes=["I can only help with movie and series recommendations. Try asking for a genre, mood, or language!"],
        )

    catalog = load_catalog()
    by_id = {str(r["title_id"]): r for r in catalog}

    # Stage A: ChromaDB semantic pre-filter (or TF-IDF fallback)
    vibe_scores: dict[str, float] = {}
    candidate_records: list[dict[str, Any]] = catalog

    if use_chroma and DEFAULT_CHROMA_DIR.exists() and parsed.vibe_text:
        try:
            where = build_chroma_where(parsed)
            hits = search_chroma(
                parsed.vibe_text,
                top_k=100,
                chroma_dir=DEFAULT_CHROMA_DIR,
                collection_name=COLLECTION_NAME,
                where=where,
            )
            if hits:
                vibe_scores = {h["title_id"]: float(h["score"]) for h in hits}
                candidate_records = [by_id[h["title_id"]] for h in hits if h["title_id"] in by_id]
        except Exception:
            vibe_scores = {}

    if not vibe_scores and parsed.vibe_text:
        chunks = [{"title_id": r["title_id"], "chunk_text": r.get("search_text", "")} for r in catalog]
        tfidf_hits = TfidfFallbackIndex(chunks).search(parsed.vibe_text, top_k=100)
        vibe_scores = {h["title_id"]: float(h["score"]) for h in tfidf_hits}

    # Stage B: Exact Python hard filters
    survivors = apply_hard_filters(candidate_records, parsed)
    if not survivors and candidate_records is not catalog:
        survivors = apply_hard_filters(catalog, parsed)

    if not survivors:
        return RetrievalResponse(
            parsed_query=parsed,
            results=[],
            no_exact_match=True,
            notes=["No exact match found for all your constraints."],
        )

    ranked = _score_and_diversify(survivors, vibe_scores, parsed, top_k=cap)
    notes = list(parsed.ambiguities)
    return RetrievalResponse(
        parsed_query=parsed,
        results=ranked,
        no_exact_match=False,
        notes=notes,
    )
