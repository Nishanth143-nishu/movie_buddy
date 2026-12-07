"""Vibe document chunker for Movie Buddy (Phase 2 — 1:1 Metadata-Enriched Vibe Document)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_CATALOG_PATH = Path("data/processed/catalog.json")
DEFAULT_CHUNKS_JSON = Path("data/processed/chunks.json")
DEFAULT_CHUNKS_CSV = Path("data/processed/chunks.csv")
MAX_CHUNK_WORDS = 280  # ~380 tokens, safely under 512-token embedding limit


def _clean_str(value: Any) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).split()).strip()
    return "" if text.lower() == "unknown" else text


def _join_list(values: Any) -> str:
    if not values or not isinstance(values, list):
        return ""
    cleaned = [_clean_str(v) for v in values]
    return ", ".join(v for v in cleaned if v)


def build_vibe_chunk(record: dict[str, Any], max_words: int = MAX_CHUNK_WORDS) -> str:
    """Build one front-loaded, metadata-enriched vibe document for a single title."""
    title = _clean_str(record.get("title")) or str(record.get("title_id", "Untitled"))
    year = _clean_str(record.get("release_year"))
    title_header = f"{title} ({year})" if year else title

    title_type = _clean_str(record.get("type"))
    language = _clean_str(record.get("language"))
    header_parts = [p for p in (title_header, title_type, language) if p]
    header_line = " | ".join(header_parts)

    vibe_fields = [
        ("Genres", _join_list(record.get("genres"))),
        ("Mood", _join_list(record.get("mood"))),
        ("Themes", _join_list(record.get("themes"))),
        ("Intensity", _clean_str(record.get("intensity"))),
        ("Watch with", _join_list(record.get("watch_with"))),
        ("Keywords", _join_list(record.get("keywords"))),
    ]
    vibe_parts = [f"{label}: {val}" for label, val in vibe_fields if val]

    front = " | ".join([header_line] + vibe_parts)

    hook = _clean_str(record.get("hook"))
    overview = _clean_str(record.get("overview"))

    front_words = front.split()
    remaining = max(0, max_words - len(front_words))

    body_segments: list[str] = []
    if hook and remaining > 0:
        hook_words = hook.split()
        if len(hook_words) <= remaining:
            body_segments.append(hook)
            remaining -= len(hook_words)
        else:
            body_segments.append(" ".join(hook_words[:remaining]) + "...")
            remaining = 0

    if overview and remaining > 0:
        overview_words = overview.split()
        if len(overview_words) <= remaining:
            body_segments.append(overview)
        else:
            body_segments.append(" ".join(overview_words[:remaining]) + "...")

    if body_segments:
        return f"{front} | {' '.join(body_segments)}"
    return front


def build_and_save_chunks(
    catalog_path: Path | str = DEFAULT_CATALOG_PATH,
    chunks_json_path: Path | str = DEFAULT_CHUNKS_JSON,
    chunks_csv_path: Path | str = DEFAULT_CHUNKS_CSV,
    max_words: int = MAX_CHUNK_WORDS,
) -> list[dict[str, Any]]:
    """Build 1:1 vibe chunks from catalog.json and save to data/processed/."""
    with Path(catalog_path).open("r", encoding="utf-8") as fh:
        catalog: list[dict[str, Any]] = json.load(fh)

    chunks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for record in catalog:
        title_id = str(record["title_id"])
        if title_id in seen_ids:
            continue
        seen_ids.add(title_id)
        chunk_text = build_vibe_chunk(record, max_words=max_words)
        chunks.append(
            {
                "title_id": title_id,
                "chunk_text": chunk_text,
                "word_count": len(chunk_text.split()),
            }
        )

    json_out = Path(chunks_json_path)
    json_out.parent.mkdir(parents=True, exist_ok=True)
    with json_out.open("w", encoding="utf-8") as fh:
        json.dump(chunks, fh, ensure_ascii=False, indent=2)

    pd.DataFrame(chunks).to_csv(chunks_csv_path, index=False)
    return chunks


if __name__ == "__main__":
    result = build_and_save_chunks()
    max_w = max(c["word_count"] for c in result)
    print(f"Generated {len(result)} chunks (max_words={max_w}) -> {DEFAULT_CHUNKS_JSON}")
    for sample in result[:2]:
        print("\n--- SAMPLE CHUNK ---")
        print(f"title_id: {sample['title_id']} (words={sample['word_count']})")
        print(sample["chunk_text"])
