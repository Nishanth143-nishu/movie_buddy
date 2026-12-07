"""Deterministic rule-based query parser and session merger (Phase 4, no LLM)."""

from __future__ import annotations

import re

from app.loader import LANGUAGE_MAP
from app.schemas import StructuredQuery

_SESSION_STORE: dict[str, StructuredQuery] = {}

_KNOWN_PLATFORMS = (
    "Netflix",
    "Amazon Prime Video",
    "Prime Video",
    "JioHotstar",
    "Hotstar",
    "JioCinema",
    "ZEE5",
    "SonyLIV",
    "aha",
    "Sun NXT",
    "YouTube",
    "Apple TV",
)

_KNOWN_GENRES = (
    "horror",
    "thriller",
    "comedy",
    "drama",
    "action",
    "romance",
    "sci-fi",
    "science fiction",
    "documentary",
    "animation",
    "crime",
    "mystery",
    "family",
    "adventure",
    "fantasy",
)

_OFF_TOPIC_PATTERNS = (
    r"\bweather\b",
    r"\bstock\s+price\b",
    r"\bwrite\s+(?:python|code|sql)\b",
    r"\bbook\s+(?:flight|ticket|hotel)\b",
    r"\brecipe\b",
    r"\bhomework\b",
)

_VAGUE_PATTERNS = {
    "something good",
    "anything",
    "recommend a movie",
    "suggest something",
    "what should i watch",
    "good movies",
}


def _extract_languages(text: str) -> tuple[list[str], list[str]]:
    included: list[str] = []
    excluded: list[str] = []
    lowered = text.lower()

    for token, canonical in LANGUAGE_MAP.items():
        if len(token) <= 2 and token != "kn":
            continue
        if re.search(rf"\b(?:not|no|except|exclude)\s+{re.escape(token)}\b", lowered):
            if canonical not in excluded:
                excluded.append(canonical)
        elif re.search(rf"\b{re.escape(token)}\b", lowered):
            if canonical not in included:
                included.append(canonical)

    included = [lang for lang in included if lang not in excluded]
    return included, excluded


def _extract_runtime(text: str) -> tuple[int | None, int | None]:
    lowered = text.lower()
    max_rt: int | None = None
    min_rt: int | None = None

    m_hours = re.search(r"(?:under|less than|below|max|within)\s+(\d+(?:\.\d+)?)\s*(?:hours?|hrs?)\b", lowered)
    if m_hours:
        max_rt = int(round(float(m_hours.group(1)) * 60))

    m_mins = re.search(r"(?:under|less than|below|max|within)\s+(\d+)\s*(?:minutes?|mins?|m)\b", lowered)
    if m_mins:
        val = int(m_mins.group(1))
        max_rt = min(max_rt, val) if max_rt is not None else val

    m_min = re.search(r"(?:over|more than|above|at least)\s+(\d+)\s*(?:minutes?|mins?)\b", lowered)
    if m_min:
        min_rt = int(m_min.group(1))

    if max_rt is None and re.search(r"\bshort\b", lowered):
        max_rt = 100

    return max_rt, min_rt


def parse_query(raw_query: str, session_id: str | None = None) -> StructuredQuery:
    """Parse free-text query into StructuredQuery using deterministic regex & keyword rules."""
    text = " ".join(raw_query.split()).strip()
    lowered = text.lower()

    if any(re.search(pat, lowered) for pat in _OFF_TOPIC_PATTERNS):
        return StructuredQuery(raw_query=text, is_off_topic=True)

    languages, exclude_languages = _extract_languages(text)
    max_runtime_min, min_runtime_min = _extract_runtime(text)

    title_type: str | None = None
    if re.search(r"\b(?:series|show|shows|tv|web series|miniseries|season|seasons)\b", lowered):
        title_type = "series"
    elif re.search(r"\b(?:movie|movies|film|films)\b", lowered):
        title_type = "movie"

    max_seasons: int | None = None
    if re.search(r"\b(?:one season|1 season|single season|miniseries)\b", lowered):
        max_seasons = 1
        title_type = "series"

    access_types: list[str] = []
    if re.search(r"\bfree(?:\s+to\s+watch)?\b", lowered):
        access_types.append("free")
    if re.search(r"\bsubscription\b", lowered):
        access_types.append("subscription")
    if re.search(r"\brent\b", lowered):
        access_types.append("rent")
    if re.search(r"\bbuy\b", lowered):
        access_types.append("buy")

    platforms: list[str] = []
    for plat in _KNOWN_PLATFORMS:
        if re.search(rf"\b{re.escape(plat.lower())}\b", lowered):
            canonical_plat = "Amazon Prime Video" if plat.lower() == "prime video" else plat
            if canonical_plat == "Hotstar":
                canonical_plat = "JioHotstar"
            if canonical_plat not in platforms:
                platforms.append(canonical_plat)

    exclude_genres: list[str] = []
    for genre in _KNOWN_GENRES:
        if re.search(rf"\b(?:no|not|except|without|exclude)\s+{re.escape(genre)}\b", lowered):
            exclude_genres.append(genre.title())

    year_from: int | None = None
    year_to: int | None = None
    m_after = re.search(r"\b(?:after|since|from)\s+(19\d{2}|20\d{2})\b", lowered)
    if m_after:
        year_from = int(m_after.group(1))
    m_decade = re.search(r"\b(19\d0|20\d0)s\b", lowered)
    if m_decade:
        start = int(m_decade.group(1))
        year_from = start
        year_to = start + 9
    elif re.search(r"\b90s\b", lowered):
        year_from, year_to = 1990, 1999

    min_rating: float | None = None
    m_rating = re.search(r"\b(?:rating\s*(?:above|over|>=?|at least)?\s*)(\d(?:\.\d)?)\b", lowered)
    if m_rating:
        min_rating = float(m_rating.group(1))

    is_vague = lowered in _VAGUE_PATTERNS or len(lowered.split()) <= 2 and not (
        languages or title_type or max_runtime_min or access_types or platforms
    )
    ambiguities = ["Query is broad; ranked by overall rating and popularity."] if is_vague else []

    parsed = StructuredQuery(
        raw_query=text,
        vibe_text=text,
        languages=languages,
        exclude_languages=exclude_languages,
        type=title_type,  # type: ignore[arg-type]
        max_runtime_min=max_runtime_min,
        min_runtime_min=min_runtime_min,
        max_seasons=max_seasons,
        access_types=access_types,
        platforms=platforms,
        min_rating=min_rating,
        year_from=year_from,
        year_to=year_to,
        exclude_genres=exclude_genres,
        is_off_topic=False,
        is_vague=is_vague,
        ambiguities=ambiguities,
    )

    if session_id:
        prior = _SESSION_STORE.get(session_id)
        if prior is not None:
            parsed = _merge_session(prior, parsed)
        _SESSION_STORE[session_id] = parsed

    return parsed


def _merge_session(prior: StructuredQuery, delta: StructuredQuery) -> StructuredQuery:
    """Merge follow-up delta constraints onto prior session query."""
    merged = prior.model_copy(deep=True)
    merged.raw_query = delta.raw_query
    if delta.vibe_text:
        merged.vibe_text = f"{prior.vibe_text} {delta.vibe_text}".strip()
    if delta.languages:
        merged.languages = delta.languages
    if delta.exclude_languages:
        merged.exclude_languages = delta.exclude_languages
    if delta.type is not None:
        merged.type = delta.type
    if delta.max_runtime_min is not None:
        merged.max_runtime_min = delta.max_runtime_min
    if delta.min_runtime_min is not None:
        merged.min_runtime_min = delta.min_runtime_min
    if delta.max_seasons is not None:
        merged.max_seasons = delta.max_seasons
    if delta.access_types:
        merged.access_types = delta.access_types
    if delta.platforms:
        merged.platforms = delta.platforms
    if delta.exclude_genres:
        merged.exclude_genres = list(set(merged.exclude_genres + delta.exclude_genres))
    return merged
