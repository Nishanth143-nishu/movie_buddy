"""Unit and integration tests for Phase 5 grounded explanations (T6, R9)."""

from app.explain import (
    DEFAULT_GROQ_MODEL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_TEMPERATURE,
    explain_recommendations,
)
from app.ranker import retrieve
from app.schemas import RankedCandidate, RetrievalResponse, StructuredQuery


def test_groq_config_constants() -> None:
    """Verify free-tier model, temperature=0.2, and max_tokens=500."""
    assert DEFAULT_GROQ_MODEL == "openai/gpt-oss-20b"
    assert DEFAULT_TEMPERATURE == 0.2
    assert DEFAULT_MAX_TOKENS == 500


def test_t6_no_api_key_template_fallback() -> None:
    """T6: Full explanation functionality when GROQ_API_KEY is unset."""
    retrieval = retrieve("Family thriller movie in Malayalam or Tamil, no horror", use_chroma=False)
    out = explain_recommendations(retrieval, api_key="")
    assert out["used_llm"] is False
    assert len(out["items"]) == len(retrieval.results)
    for item in out["items"]:
        assert item["hook"]
        assert item["why_it_matches"]


def test_no_exact_match_explanation() -> None:
    """R8: Empty/no-match retrieval returns honest message and empty items."""
    retrieval = retrieve("Kannada documentary series under 20 minutes, free", use_chroma=False)
    out = explain_recommendations(retrieval, api_key="")
    assert out["used_llm"] is False
    assert out["items"] == []
    assert "no exact match" in (out["message"] or "").lower()


def test_dubbed_audio_and_hook_reuse_in_template() -> None:
    """Dataset hook is reused and dubbed audio is noted in why_it_matches."""
    cand = RankedCandidate(
        title_id="m_1",
        title="Sample Film",
        type="movie",
        language="Tamil",
        release_year=2023,
        runtime_min=115,
        rating=7.8,
        genres=["Thriller", "Family"],
        language_match_source="dubbed",
        record={
            "hook": "One night changes everything.",
            "overview": "A family faces an unexpected crisis.",
            "mood": ["Tense"],
            "themes": ["Family"],
        },
    )
    resp = RetrievalResponse(parsed_query=StructuredQuery(raw_query="tamil thriller"), results=[cand])
    out = explain_recommendations(resp, api_key="")
    item = out["items"][0]
    assert item["hook"] == "One night changes everything."
    assert "dubbed audio" in item["why_it_matches"].lower()
