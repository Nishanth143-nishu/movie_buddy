"""Pydantic schemas for structured queries, retrieval results, and API responses."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class StructuredQuery(BaseModel):
    """Parsed user intent and hard/soft constraints."""

    raw_query: str = ""
    vibe_text: str = ""
    languages: list[str] = Field(default_factory=list)
    exclude_languages: list[str] = Field(default_factory=list)
    type: Literal["movie", "series"] | None = None
    max_runtime_min: int | None = None
    min_runtime_min: int | None = None
    max_seasons: int | None = None
    access_types: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)
    min_rating: float | None = None
    year_from: int | None = None
    year_to: int | None = None
    exclude_genres: list[str] = Field(default_factory=list)
    is_off_topic: bool = False
    is_vague: bool = False
    ambiguities: list[str] = Field(default_factory=list)


class RankedCandidate(BaseModel):
    """A retrieved title with similarity + final ranking scores and match metadata."""

    title_id: str
    title: str
    type: str
    language: str
    release_year: int | str
    runtime_min: int | str
    seasons: int | str | None = None
    rating: float | str
    genres: list[str] = Field(default_factory=list)
    vibe_score: float = 0.0
    final_score: float = 0.0
    language_match_source: str = "none"
    relaxed_constraint: str | None = None
    record: dict[str, Any] = Field(default_factory=dict)


class RetrievalResponse(BaseModel):
    """Output of Phase 4 retrieval pipeline."""

    parsed_query: StructuredQuery
    results: list[RankedCandidate] = Field(default_factory=list)
    no_exact_match: bool = False
    notes: list[str] = Field(default_factory=list)
