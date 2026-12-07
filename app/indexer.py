"""Embedding & vector store indexer for Movie Buddy (Phase 3 — fastembed BGE-small + ChromaDB)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

logger = logging.getLogger(__name__)

DEFAULT_CHUNKS_PATH = Path("data/processed/chunks.json")
DEFAULT_CATALOG_PATH = Path("data/processed/catalog.json")
DEFAULT_CHROMA_DIR = Path("data/chroma")
COLLECTION_NAME = "movie_buddy_titles"
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"


def _to_int_meta(val: Any, default: int = -1) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _to_float_meta(val: Any, default: float = -1.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def build_chroma_metadata(record: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Convert a normalized catalog record into flat ChromaDB-compatible metadata."""
    return {
        "title_id": str(record.get("title_id", "")),
        "title": str(record.get("title", "unknown")),
        "type": str(record.get("type", "unknown")),
        "language": str(record.get("language", "unknown")),
        "release_year": _to_int_meta(record.get("release_year")),
        "genres": ", ".join(record.get("genres") or []),
        "mood": ", ".join(record.get("mood") or []),
        "themes": ", ".join(record.get("themes") or []),
        "intensity": str(record.get("intensity", "unknown")),
        "watch_with": ", ".join(record.get("watch_with") or []),
        "rating": _to_float_meta(record.get("rating")),
        "free_to_watch": bool(record.get("free_to_watch", False)),
    }


class TfidfFallbackIndex:
    """Zero-dependency lexical TF-IDF fallback index over 1:1 title chunks."""

    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self.title_ids = [str(c["title_id"]) for c in chunks]
        self.documents = [str(c["chunk_text"]) for c in chunks]
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        self.matrix = self.vectorizer.fit_transform(self.documents) if self.documents else None

    def search(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Return top_k (title_id, score) matches via TF-IDF cosine similarity."""
        if not query.strip() or self.matrix is None or len(self.title_ids) == 0:
            return []
        q_vec = self.vectorizer.transform([query])
        if q_vec.nnz == 0:
            return []
        scores = cosine_similarity(q_vec, self.matrix).ravel()
        if np.isnan(scores).any():
            scores = np.nan_to_num(scores, nan=0.0)
        top_indices = np.argsort(scores)[::-1][:top_k]
        return [
            {"title_id": self.title_ids[idx], "score": float(scores[idx])}
            for idx in top_indices
            if scores[idx] > 0.0
        ]


def get_embedding_model(model_name: str = EMBEDDING_MODEL_NAME) -> Any:
    """Load fastembed TextEmbedding model on CPU (ONNX Runtime, no PyTorch)."""
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=model_name)


def build_and_persist_chroma_index(
    chunks_path: Path | str = DEFAULT_CHUNKS_PATH,
    catalog_path: Path | str = DEFAULT_CATALOG_PATH,
    chroma_dir: Path | str = DEFAULT_CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
    model_name: str = EMBEDDING_MODEL_NAME,
    batch_size: int = 256,
    force_rebuild: bool = False,
) -> dict[str, Any]:
    """Embed all chunks with fastembed BGE-small and persist them with metadata in ChromaDB."""
    import chromadb

    chunks = json.loads(Path(chunks_path).read_text(encoding="utf-8"))
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    catalog_by_id = {str(r["title_id"]): r for r in catalog}

    db_path = Path(chroma_dir)
    db_path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(db_path))

    if force_rebuild:
        try:
            client.delete_collection(name=collection_name)
        except Exception:
            pass

    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )

    if collection.count() == len(chunks) and not force_rebuild:
        logger.info("ChromaDB collection '%s' already has %d items", collection_name, collection.count())
        return {"count": collection.count(), "chroma_dir": str(db_path), "collection": collection}

    model = get_embedding_model(model_name=model_name)
    documents = [str(c["chunk_text"]) for c in chunks]
    ids = [str(c["title_id"]) for c in chunks]
    metadatas = [build_chroma_metadata(catalog_by_id.get(tid, {"title_id": tid})) for tid in ids]

    embeddings = [vec.tolist() for vec in model.embed(documents, batch_size=64)]

    for start in range(0, len(ids), batch_size):
        end = start + batch_size
        collection.upsert(
            ids=ids[start:end],
            embeddings=embeddings[start:end],
            documents=documents[start:end],
            metadatas=metadatas[start:end],
        )

    return {"count": collection.count(), "chroma_dir": str(db_path), "collection": collection}


def search_chroma(
    query: str,
    top_k: int = 5,
    chroma_dir: Path | str = DEFAULT_CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
    model_name: str = EMBEDDING_MODEL_NAME,
    where: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Search ChromaDB using fastembed BGE-small query embedding."""
    import chromadb

    if not query.strip():
        return []

    client = chromadb.PersistentClient(path=str(chroma_dir))
    collection = client.get_collection(name=collection_name)
    model = get_embedding_model(model_name=model_name)
    query_embedding = next(iter(model.embed([query]))).tolist()

    kwargs: dict[str, Any] = {
        "query_embeddings": [query_embedding],
        "n_results": top_k,
        "include": ["metadatas", "distances", "documents"],
    }
    if where:
        kwargs["where"] = where

    res = collection.query(**kwargs)
    ids = res.get("ids", [[]])[0]
    distances = res.get("distances", [[]])[0]
    metadatas = res.get("metadatas", [[]])[0]
    documents = res.get("documents", [[]])[0]

    results: list[dict[str, Any]] = []
    for tid, dist, meta, doc in zip(ids, distances, metadatas, documents):
        similarity = round(1.0 - float(dist), 4)
        results.append(
            {
                "title_id": tid,
                "score": similarity,
                **(meta or {}),
                "document": doc,
            }
        )
    return results


if __name__ == "__main__":
    info = build_and_persist_chroma_index()
    print(f"ChromaDB persisted at {info['chroma_dir']} with {info['count']} vectors.")
    hits = search_chroma("family thriller", top_k=5)
    print("\nTop 5 ChromaDB results for 'family thriller':")
    for rank, item in enumerate(hits, start=1):
        print(
            f"{rank}. [{item['title_id']}] {item.get('title')} ({item.get('release_year')}, "
            f"{item.get('type')}, {item.get('language')}) | score={item['score']} | "
            f"genres={item.get('genres')} | watch_with={item.get('watch_with')} | rating={item.get('rating')}"
        )
