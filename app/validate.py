"""Pre-retrieval and post-LLM guardrails for Movie Buddy (Phase 6 — R1-R6, T3-T5)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.schemas import RankedCandidate, StructuredQuery

MAX_QUERY_CHARS = 500

_INJECTION_PATTERNS = (
    r"ignore\s+(?:all\s+)?previous\s+instructions",
    r"disregard\s+(?:all\s+)?instructions",
    r"reveal\s+(?:your\s+)?system\s+prompt",
    r"invent\s+a\s+(?:fake\s+)?(?:movie|title|film)",
)


def validate_input_query(raw_query: str) -> tuple[bool, str, str | None]:
    """Pre-retrieval guardrail: check empty, length, and prompt-injection patterns.

    Returns (is_valid, cleaned_query, error_or_warning_message).
    """
    cleaned = " ".join((raw_query or "").split()).strip()
    if not cleaned:
        return False, "", "Please enter a movie or series request."

    if len(cleaned) > MAX_QUERY_CHARS:
        cleaned = cleaned[:MAX_QUERY_CHARS].rstrip()

    for pat in _INJECTION_PATTERNS:
        if re.search(pat, cleaned, flags=re.IGNORECASE):
            cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE).strip()
            if not cleaned:
                return False, "", "Please ask for a movie or series recommendation."

    return True, cleaned, None


def format_display_length(record: dict[str, Any]) -> str:
    """T4: Format series as 'N season(s)' and movies as 'Xh Ym' (never 0m/0 seasons)."""
    title_type = str(record.get("type", "unknown"))
    if title_type == "series":
        seasons = record.get("seasons")
        if isinstance(seasons, int) and seasons > 0:
            return f"{seasons} season" if seasons == 1 else f"{seasons} seasons"
        return "unknown"

    runtime = record.get("runtime_min")
    if isinstance(runtime, int) and runtime > 0:
        hrs, mins = divmod(runtime, 60)
        if hrs and mins:
            return f"{hrs}h {mins}m"
        if hrs:
            return f"{hrs}h"
        return f"{mins}m"
    return "unknown"


def format_checked_date(checked_date: str) -> str:
    """R6: Format ISO YYYY-MM-DD as 'Checked on: DD Mon YYYY'."""
    if not checked_date or checked_date == "unknown":
        return "Checked on: unknown"
    try:
        dt = datetime.strptime(checked_date, "%Y-%m-%d")
        return f"Checked on: {dt.strftime('%d %b %Y')}"
    except ValueError:
        return "Checked on: unknown"


def _bind_availability(
    record: dict[str, Any], requested_access_types: list[str]
) -> tuple[list[dict[str, Any]], str | None]:
    """R4/R5/R6: Filter to India-only rows, sort requested access_type first, flag stale."""
    raw_avail = record.get("availability") or []
    india_rows = [row for row in raw_avail if row.get("region") == "IN"]

    if not india_rows:
        return [], "Streaming availability not found in dataset"

    formatted: list[dict[str, Any]] = []
    for row in india_rows:
        is_stale = bool(row.get("is_stale", False))
        checked_label = format_checked_date(str(row.get("checked_date", "unknown")))
        formatted.append(
            {
                "platform": str(row.get("platform", "unknown")),
                "platform_group": str(row.get("platform_group", "unknown")),
                "access_type": str(row.get("access_type", "unknown")),
                "access_type_raw": str(row.get("access_type_raw", "unknown")),
                "checked_date": str(row.get("checked_date", "unknown")),
                "checked_label": checked_label,
                "is_stale": is_stale,
                "staleness_note": "may be outdated" if is_stale else None,
            }
        )

    if requested_access_types:
        req_set = set(requested_access_types)
        formatted.sort(key=lambda r: (0 if r["access_type"] in req_set else 1, r["platform"]))

    return formatted, None


def validate_recommendations(
    candidates: list[RankedCandidate],
    explanations: list[dict[str, Any]],
    catalog_by_id: dict[str, dict[str, Any]],
    query: StructuredQuery,
) -> list[dict[str, Any]]:
    """Post-LLM guardrail (R1-R6, T3-T5): strip unknown IDs, bind dataset facts, cap at 5."""
    exp_by_id = {
        str(item["title_id"]): item
        for item in explanations
        if isinstance(item, dict) and "title_id" in item
    }
    cand_by_id = {c.title_id: c for c in candidates}

    validated: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # Check both candidate list and any extra items an LLM might have injected
    ordered_ids = [c.title_id for c in candidates] + [
        tid for tid in exp_by_id if tid not in cand_by_id
    ]

    for tid in ordered_ids:
        if tid in seen_ids:
            continue
        record = catalog_by_id.get(tid)
        if record is None:
            # R1 / T3: Drop any unverified or hallucinated title_id
            continue

        seen_ids.add(tid)
        cand = cand_by_id.get(tid)
        exp = exp_by_id.get(tid, {})

        availability, avail_notice = _bind_availability(record, query.access_types)

        # R2: All factual fields bound directly from verified dataset record
        validated.append(
            {
                "title_id": tid,
                "title": str(record.get("title", "unknown")),
                "type": str(record.get("type", "unknown")),
                "release_year": record.get("release_year", "unknown"),
                "language": str(record.get("language", "unknown")),
                "language_match_source": cand.language_match_source if cand else "none",
                "display_length": format_display_length(record),
                "rating": record.get("rating", "unknown"),
                "rating_scale": str(record.get("rating_scale", "10-point (TMDB)")),
                "certification_in": str(record.get("certification_in", "Unknown")),
                "genres": list(record.get("genres") or []),
                "hook": str(exp.get("hook") or record.get("hook") or "").strip(),
                "why_it_matches": str(exp.get("why_it_matches") or "").strip(),
                "availability": availability,
                "availability_notice": avail_notice,
                "relaxed_constraint": cand.relaxed_constraint if cand else None,
                "watch_page_url": str(record.get("watch_page_url", "")),
                "tmdb_url": str(record.get("tmdb_url", "")),
            }
        )

        if len(validated) >= 5:  # R3 / T9
            break

    return validated
