"""FastAPI server for Movie Buddy (serves ui/index.html and /api/* endpoints)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app.explain import explain_recommendations
from app.ranker import load_catalog, retrieve
from app.validate import validate_input_query, validate_recommendations

UI_INDEX_PATH = Path("ui/index.html")

app = FastAPI(title="Movie Buddy", version="0.1.0")


class RecommendRequest(BaseModel):
    query: str
    session_id: str | None = None


@app.get("/")
def serve_ui() -> FileResponse:
    """Serve the single-page Movie Buddy UI."""
    return FileResponse(UI_INDEX_PATH)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Return service health status for Render health checks."""
    return {"status": "ok"}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    """Return catalog metadata (counts and distinct normalized filter values)."""
    catalog = load_catalog()
    languages = sorted({str(r.get("language", "")) for r in catalog if r.get("language")})
    types = sorted({str(r.get("type", "")) for r in catalog if r.get("type")})
    return {
        "total_titles": len(catalog),
        "languages": languages,
        "types": types,
        "access_types": ["subscription", "free", "rent", "buy"],
    }


@app.post("/api/recommend")
def recommend(req: RecommendRequest) -> JSONResponse:
    """Run Phase 4-6 pipeline: input guardrail -> retrieve -> explain -> validate."""
    is_valid, cleaned_query, err_msg = validate_input_query(req.query)
    if not is_valid:
        return JSONResponse(
            status_code=400,
            content={"detail": err_msg or "Invalid query."},
        )

    use_chroma = os.getenv("USE_CHROMA", "true").strip().lower() != "false"
    retrieval = retrieve(cleaned_query, session_id=req.session_id, use_chroma=use_chroma)
    explanation = explain_recommendations(retrieval)

    catalog = load_catalog()
    catalog_by_id = {str(r["title_id"]): r for r in catalog}
    validated_cards = validate_recommendations(
        candidates=retrieval.results,
        explanations=explanation.get("items", []),
        catalog_by_id=catalog_by_id,
        query=retrieval.parsed_query,
    )

    return JSONResponse(
        content={
            "parsed_query": retrieval.parsed_query.model_dump(),
            "results": validated_cards,
            "no_exact_match": retrieval.no_exact_match,
            "notes": retrieval.notes,
            "message": explanation.get("message"),
            "used_llm": explanation.get("used_llm", False),
        }
    )
