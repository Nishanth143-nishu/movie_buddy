"""End-to-end FastAPI + UI serving tests for Phase 7."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_serve_ui_index() -> None:
    """GET / serves ui/index.html."""
    res = client.get("/")
    assert res.status_code == 200
    assert "Movie Buddy" in res.text
    assert "/api/recommend" in res.text


def test_api_meta() -> None:
    """GET /api/meta returns catalog count and filter options."""
    res = client.get("/api/meta")
    assert res.status_code == 200
    data = res.json()
    assert data["total_titles"] == 3000
    assert "Kannada" in data["languages"]
    assert "free" in data["access_types"]


def test_api_recommend_valid_and_empty(monkeypatch) -> None:
    """POST /api/recommend returns validated cards and rejects empty queries."""
    monkeypatch.setenv("USE_CHROMA", "false")
    bad = client.post("/api/recommend", json={"query": "   "})
    assert bad.status_code == 400

    ok = client.post(
        "/api/recommend",
        json={"query": "Family thriller movie in Malayalam or Tamil, no horror"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["no_exact_match"] is False
    assert 1 <= len(body["results"]) <= 5
    first = body["results"][0]
    assert "display_length" in first
    assert "availability" in first
