import json

from fastapi.testclient import TestClient

from src.main import app


def test_health_and_static():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["retention"] == "memory-only"
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert "OrbitIntern" in response.text
        assert client.get("/static/app.js").status_code == 200


def test_invalid_input_and_origin():
    with TestClient(app) as client:
        assert client.post("/api/scan", data={"field": "nonsense"}).status_code == 422
        assert client.post("/api/scan", data={"text": " "}).status_code == 422
        assert client.post("/api/scan", data={"field": "finance"}, headers={"Origin": "https://elsewhere.example"}).status_code == 403
        assert client.post("/api/scan", files={"file": ("bad.pdf", b"bad", "application/pdf")}).status_code == 422
        assert app.state.active_scans == 0


def test_stream_protocol_and_profile(monkeypatch):
    async def mock_events(profile, sources, leaders):
        assert profile.skills == ["python", "sql"]
        yield {"event": "source_ping", "source": "Example", "status": "querying"}
        yield {"event": "complete", "total_found": 0, "graphical_abstract": {}}
    monkeypatch.setattr("src.main.scan_events", mock_events)
    with TestClient(app) as client:
        response = client.post("/api/scan", data={"text": "Python SQL", "field": "computer_science"})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert [event["event"] for event in events] == ["profile", "source_ping", "complete"]
        assert app.state.active_scans == 0


def test_scan_limit():
    with TestClient(app) as client:
        app.state.active_scans = 1
        assert client.post("/api/scan", data={"field": "finance"}).status_code == 429
        app.state.active_scans = 0


def test_sample_scan_uses_no_live_client(monkeypatch):
    def reject_outbound_client(*args, **kwargs):
        raise AssertionError("Sample scan created a live HTTP client")

    monkeypatch.setattr("src.fetcher.client.httpx.AsyncClient", reject_outbound_client)
    with TestClient(app) as client:
        response = client.post("/api/scan", data={"mode": "sample"})
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        roles = [event for event in events if event["event"] == "role_found"]
        assert len(roles) == 4
        assert all(role["is_sample"] and not role["url"] for role in roles)
        assert any("python" in role["matched_keywords"] for role in roles)
        digest = events[-1]["graphical_abstract"]
        assert digest["is_sample"] and digest["total_queried"] == 0
        assert app.state.active_scans == 0
