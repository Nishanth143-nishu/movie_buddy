"""Two-stage hard filter engine: ChromaDB `where` pre-filter + exact Python post-filter (R7, R8, T10)."""

from __future__ import annotations

from typing import Any

from app.schemas import StructuredQuery


def build_chroma_where(query: StructuredQuery) -> dict[str, Any] | None:
    """Build a ChromaDB `where` metadata filter for coarse pre-filtering."""
    clauses: list[dict[str, Any]] = []

    if query.type:
        clauses.append({"type": query.type})
    if query.languages:
        if len(query.languages) == 1:
            clauses.append({"language": query.languages[0]})
        else:
            clauses.append({"language": {"$in": query.languages}})
    if "free" in query.access_types:
        clauses.append({"free_to_watch": True})
    if query.year_from is not None:
        clauses.append({"release_year": {"$gte": query.year_from}})
    if query.year_to is not None:
        clauses.append({"release_year": {"$lte": query.year_to}})
    if query.min_rating is not None:
        clauses.append({"rating": {"$gte": query.min_rating}})

    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _matches_availability(record: dict[str, Any], query: StructuredQuery) -> bool:
    """Enforce India-only cross-field platform + access_type predicate (R5, R7)."""
    if not query.access_types and not query.platforms:
        return True

    avail_rows = record.get("availability") or []
    for row in avail_rows:
        if row.get("region") != "IN":
            continue
        if query.access_types and row.get("access_type") not in query.access_types:
            continue
        if query.platforms:
            plat = str(row.get("platform", "")).lower()
            plat_group = str(row.get("platform_group", "")).lower()
            if not any(p.lower() in (plat, plat_group) or p.lower() in plat for p in query.platforms):
                continue
        return True
    return False


def matches_hard_filters(record: dict[str, Any], query: StructuredQuery) -> tuple[bool, str]:
    """Return (passes, language_match_source) for a single normalized catalog record."""
    # Type
    if query.type and record.get("type") != query.type:
        return False, "none"

    # Language (original first, then dubbed)
    lang_source = "none"
    orig_lang = str(record.get("language", ""))
    dubbed = [str(x) for x in (record.get("dubbed_languages") or [])]

    if query.exclude_languages:
        if orig_lang in query.exclude_languages:
            return False, "none"

    if query.languages:
        if orig_lang in query.languages:
            lang_source = "original"
        elif any(d in query.languages for d in dubbed):
            lang_source = "dubbed"
        else:
            return False, "none"

    # Runtime (T10: exclude 'unknown' when runtime filter is active)
    if query.max_runtime_min is not None or query.min_runtime_min is not None:
        rt = record.get("runtime_min")
        if rt == "unknown" or not isinstance(rt, (int, float)):
            return False, "none"
        if query.max_runtime_min is not None and rt > query.max_runtime_min:
            return False, "none"
        if query.min_runtime_min is not None and rt < query.min_runtime_min:
            return False, "none"

    # Seasons (series only)
    if query.max_seasons is not None:
        if record.get("type") != "series":
            return False, "none"
        seasons = record.get("seasons")
        if seasons == "unknown" or not isinstance(seasons, (int, float)) or seasons > query.max_seasons:
            return False, "none"

    # Year bounds
    if query.year_from is not None or query.year_to is not None:
        yr = record.get("release_year")
        if yr == "unknown" or not isinstance(yr, int):
            return False, "none"
        if query.year_from is not None and yr < query.year_from:
            return False, "none"
        if query.year_to is not None and yr > query.year_to:
            return False, "none"

    # Rating
    if query.min_rating is not None:
        rating = record.get("rating")
        if rating == "unknown" or not isinstance(rating, (int, float)) or rating < query.min_rating:
            return False, "none"

    # Genre exclusions (T8)
    if query.exclude_genres:
        rec_genres = {str(g).lower() for g in (record.get("genres") or [])}
        if any(eg.lower() in rec_genres for eg in query.exclude_genres):
            return False, "none"

    # India availability (free != subscription, platform match)
    if not _matches_availability(record, query):
        return False, "none"

    return True, lang_source


def apply_hard_filters(
    records: list[dict[str, Any]], query: StructuredQuery
) -> list[tuple[dict[str, Any], str]]:
    """Filter records strictly, returning (record, language_match_source) pairs."""
    survivors: list[tuple[dict[str, Any], str]] = []
    for rec in records:
        passed, lang_src = matches_hard_filters(rec, query)
        if passed:
            survivors.append((rec, lang_src))
    return survivors
