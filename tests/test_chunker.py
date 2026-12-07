"""Unit and integration tests for Phase 2 vibe document chunking."""

import json
from pathlib import Path

from app.chunker import MAX_CHUNK_WORDS, build_vibe_chunk


def test_sparse_metadata_chunk_non_empty() -> None:
    """EC-CHK-01: Sparse title still produces deterministic, non-empty chunk."""
    record = {
        "title_id": "m_99999",
        "title": "Minimal Film",
        "release_year": "unknown",
        "type": "movie",
        "language": "Kannada",
        "genres": ["Drama"],
        "mood": [],
        "themes": [],
        "intensity": "unknown",
        "watch_with": [],
        "keywords": [],
        "hook": "unknown",
        "overview": "unknown",
    }
    chunk = build_vibe_chunk(record)
    assert chunk == "Minimal Film | movie | Kannada | Genres: Drama"


def test_long_overview_truncation_preserves_front_metadata() -> None:
    """EC-CHK-02: Oversized overview is truncated while front-loaded metadata stays intact."""
    record = {
        "title_id": "m_88888",
        "title": "Long Epic",
        "release_year": 2024,
        "type": "movie",
        "language": "Hindi",
        "genres": ["Drama", "Friendship"],
        "mood": ["Feel good"],
        "themes": ["Coming of age"],
        "intensity": "Light",
        "watch_with": ["Friends"],
        "keywords": ["college", "road trip"],
        "hook": "A memorable journey.",
        "overview": " ".join(["word"] * 500),
    }
    chunk = build_vibe_chunk(record, max_words=100)
    assert "Genres: Drama, Friendship" in chunk
    assert "Mood: Feel good" in chunk
    assert "Themes: Coming of age" in chunk
    assert chunk.endswith("...")
    assert len(chunk.split()) <= 105


def test_whitespace_normalization() -> None:
    """EC-CHK-03: Newlines and extra whitespace are collapsed cleanly."""
    record = {
        "title_id": "m_77777",
        "title": "Clean\n  Title",
        "release_year": 2020,
        "type": "series",
        "language": "Tamil",
        "genres": ["Thriller"],
        "overview": "Line one.\n\n  Line two.",
    }
    chunk = build_vibe_chunk(record)
    assert "\n" not in chunk
    assert "Clean Title (2020)" in chunk
    assert "Line one. Line two." in chunk


def test_processed_chunks_cardinality_and_length() -> None:
    """EC-CHK-04: 1:1 cardinality with catalog.json and all chunks within token budget."""
    catalog = json.loads(Path("data/processed/catalog.json").read_text(encoding="utf-8"))
    chunks = json.loads(Path("data/processed/chunks.json").read_text(encoding="utf-8"))

    assert Path("data/processed/chunks.csv").exists()
    assert len(chunks) == len(catalog) == 3000
    assert [c["title_id"] for c in chunks] == [r["title_id"] for r in catalog]
    assert all(c["chunk_text"].strip() for c in chunks)
    assert all(c["word_count"] <= MAX_CHUNK_WORDS for c in chunks)
