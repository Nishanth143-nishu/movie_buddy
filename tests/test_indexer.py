"""Unit and integration tests for Phase 3 fastembed + ChromaDB & TF-IDF fallback."""

import json
from pathlib import Path

import chromadb

from app.indexer import (
    COLLECTION_NAME,
    DEFAULT_CHROMA_DIR,
    TfidfFallbackIndex,
    build_chroma_metadata,
)


def test_build_chroma_metadata_flat_types() -> None:
    """ChromaDB metadata values must be flat primitives (str, int, float, bool)."""
    meta = build_chroma_metadata(
        {
            "title_id": "m_1",
            "title": "Test",
            "type": "movie",
            "language": "Kannada",
            "release_year": 2022,
            "genres": ["Thriller", "Drama"],
            "mood": ["Tense"],
            "themes": ["Family"],
            "intensity": "Medium",
            "watch_with": ["Family"],
            "rating": 8.1,
            "free_to_watch": True,
        }
    )
    assert meta["genres"] == "Thriller, Drama"
    assert meta["watch_with"] == "Family"
    assert meta["free_to_watch"] is True
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())


def test_chroma_collection_has_all_3000_titles_and_metadata() -> None:
    """EC-IDX-01: ChromaDB collection at data/chroma/ has exact 1:1 3,000 items with metadata."""
    assert DEFAULT_CHROMA_DIR.exists()
    client = chromadb.PersistentClient(path=str(DEFAULT_CHROMA_DIR))
    collection = client.get_collection(name=COLLECTION_NAME)
    assert collection.count() == 3000

    sample = collection.get(ids=["m_1726"], include=["metadatas", "documents"])
    assert len(sample["ids"]) == 1
    meta = sample["metadatas"][0]
    assert meta["title"] == "Iron Man"
    assert meta["language"] == "English"
    assert "Action" in meta["genres"]


def test_tfidf_fallback_and_edge_cases() -> None:
    """EC-IDX-02, EC-IDX-04, EC-IDX-05: TF-IDF fallback handles valid, stopword, and empty queries."""
    chunks = json.loads(Path("data/processed/chunks.json").read_text(encoding="utf-8"))
    idx = TfidfFallbackIndex(chunks)

    hits = idx.search("family thriller", top_k=5)
    assert len(hits) == 5
    assert all(h["score"] > 0.0 for h in hits)

    # EC-IDX-04: Stopword-only / empty query
    assert idx.search("the and is of", top_k=5) == []
    assert idx.search("   ", top_k=5) == []

    # EC-IDX-05: Empty index
    empty_idx = TfidfFallbackIndex([])
    assert empty_idx.search("family thriller", top_k=5) == []
