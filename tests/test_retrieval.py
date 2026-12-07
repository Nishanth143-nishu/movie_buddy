"""Unit and integration tests for Phase 4 retrieval (T1, T2, T7, T8, T9, T10)."""

from app.filters import apply_hard_filters
from app.query_parser import parse_query
from app.ranker import retrieve


def test_t1_example_query_constraints() -> None:
    """T1: Kannada or Hindi, under 2 hours, free to watch."""
    res = retrieve(
        "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch",
        use_chroma=False,
    )
    assert res.no_exact_match is False
    assert 1 <= len(res.results) <= 5
    for item in res.results:
        assert item.language in ("Kannada", "Hindi")
        assert isinstance(item.runtime_min, int) and item.runtime_min <= 120
        assert any(
            a["region"] == "IN" and a["access_type"] == "free"
            for a in item.record["availability"]
        )


def test_t2_impossible_query_honest_no_match() -> None:
    """T2 / R8: Impossible query returns honest no_exact_match=True and empty results."""
    res = retrieve(
        "Kannada documentary series under 20 minutes, free",
        use_chroma=False,
    )
    assert res.no_exact_match is True
    assert res.results == []
    assert any("no exact match" in n.lower() for n in res.notes)


def test_t7_language_normalization_in_parser() -> None:
    """T7: 'kn' and 'kannada' normalize to 'Kannada'."""
    q1 = parse_query("feel good kn movie")
    q2 = parse_query("feel good kannada movie")
    assert q1.languages == ["Kannada"]
    assert q2.languages == ["Kannada"]


def test_t8_exclusions_enforced() -> None:
    """T8: 'not Hindi' and 'no horror' strictly exclude matching titles."""
    res = retrieve("thriller movie not Hindi no horror", use_chroma=False)
    assert len(res.results) <= 5
    for item in res.results:
        assert item.language != "Hindi"
        assert "Horror" not in item.genres


def test_t9_max_5_results_invariant() -> None:
    """T9 / R3: Never returns more than 5 results even if top_k=10."""
    res = retrieve("action movie", top_k=10, use_chroma=False)
    assert len(res.results) <= 5


def test_t10_missing_runtime_excluded_when_runtime_filtered() -> None:
    """T10: Titles with runtime_min='unknown' are excluded when max_runtime_min is set."""
    q = parse_query("movie under 2 hours")
    records = [
        {"title_id": "m_1", "type": "movie", "language": "English", "runtime_min": "unknown", "genres": ["Drama"], "availability": []},
        {"title_id": "m_2", "type": "movie", "language": "English", "runtime_min": 95, "genres": ["Drama"], "availability": []},
    ]
    survivors = apply_hard_filters(records, q)
    assert [r["title_id"] for r, _ in survivors] == ["m_2"]


def test_off_topic_query() -> None:
    """Off-topic queries return polite scope message and no results."""
    res = retrieve("What is the weather in Bangalore?", use_chroma=False)
    assert res.parsed_query.is_off_topic is True
    assert res.results == []
