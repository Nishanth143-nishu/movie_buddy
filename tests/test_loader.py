"""Unit and integration tests for Phase 1 dataset loader and normalization."""

from datetime import date
from pathlib import Path

import pandas as pd

from app.loader import (
    clean_titles,
    clean_where_to_watch,
    compute_is_stale,
    normalize_access_type,
    normalize_language,
    normalize_type,
)


def test_normalize_language_variants() -> None:
    """T7: Language normalization handles casing and short codes."""
    assert normalize_language("kannada") == "Kannada"
    assert normalize_language("KN") == "Kannada"
    assert normalize_language("  Kannada ") == "Kannada"
    assert normalize_language(None) == "unknown"


def test_normalize_type_and_access() -> None:
    """Verify type and access_type normalization rules."""
    assert normalize_type("Movie") == "movie"
    assert normalize_type("Series") == "series"
    assert normalize_type("Web Series") == "series"
    assert normalize_access_type("Free with ads") == ("free", "Free with ads")
    assert normalize_access_type("Subscription") == ("subscription", "Subscription")


def test_staleness_30_day_boundary() -> None:
    """R6 / T5: Stale only when strictly older than 30 days."""
    ref = date(2026, 12, 21)
    assert compute_is_stale("2026-11-21", reference_date=ref) is False  # exact 30 days
    assert compute_is_stale("2026-11-20", reference_date=ref) is True   # 31 days
    assert compute_is_stale("unknown", reference_date=ref) is True


def test_clean_titles_missing_fields_no_crash() -> None:
    """Missing critical fields become 'unknown' (or 'Unknown' for certification_in)."""
    df = pd.DataFrame(
        [
            {
                "title_id": None,
                "type": "Movie",
                "title": None,
                "language": "kn",
                "runtime_min": None,
                "certification_in": None,
                "genres": "Drama, Friendship, Drama",
            }
        ]
    )
    cleaned = clean_titles(df)
    assert len(cleaned) == 1
    row = cleaned[0]
    assert row["title_id"] == "auto_0"
    assert row["title"] == "unknown"
    assert row["language"] == "Kannada"
    assert row["runtime_min"] == "unknown"
    assert row["certification_in"] == "Unknown"
    assert row["genres"] == ["Drama", "Friendship"]


def test_clean_where_to_watch_india_only() -> None:
    """R5: Non-India availability rows are dropped."""
    df = pd.DataFrame(
        [
            {"title_id": "m_1", "title": "A", "platform": "Netflix", "platform_group": "Netflix", "access_type": "Subscription", "region": "US", "as_of": "2026-11-21"},
            {"title_id": "m_1", "title": "A", "platform": "YouTube", "platform_group": "YouTube", "access_type": "Free with ads", "region": "IN", "as_of": "2026-11-21"},
        ]
    )
    rows = clean_where_to_watch(df, reference_date=date(2026, 12, 1))
    assert len(rows) == 1
    assert rows[0]["region"] == "IN"
    assert rows[0]["access_type"] == "free"
    assert rows[0]["access_type_raw"] == "Free with ads"
    assert rows[0]["is_stale"] is False


def test_processed_outputs_exist() -> None:
    """Verify Phase 1 saved processed files in data/processed/ and docs/dataset_profile.md."""
    processed = Path("data/processed")
    assert (processed / "titles_cleaned.csv").exists()
    assert (processed / "where_to_watch_cleaned.csv").exists()
    assert (processed / "data_dictionary.csv").exists()
    assert (processed / "sources_and_credits.csv").exists()
    assert (processed / "catalog.json").exists()
    assert Path("docs/dataset_profile.md").exists()
