from fastapi.testclient import TestClient

from app import main
from app.main import app
from app.rag.domain_registry import is_curated_official_source
from app.rag.sources import get_official_sources


def test_linkedin_source_policy_keeps_microsoft_learn_narrow():
    sources = get_official_sources("LinkedIN")
    assert len(sources) == 6
    assert not is_curated_official_source("linkedin", "https://learn.microsoft.com/en-us/azure/oauth")
    assert not is_curated_official_source("linkedin", "https://learn.microsoft.com/en-us/linkedin/unreviewed")
    assert not is_curated_official_source("linkedin", "https://www.linkedin.com/pulse/unreviewed")


def test_linkedin_complete_guide_is_available_without_live_research(monkeypatch):
    with TestClient(app) as client:
        response = client.get("/api/guides/LinkedIN")
        assert response.status_code == 200
        guide = response.json()
        assert guide["cache_hit"]
        report = guide["report"]
        assert report["status"] == "completed"
        assert report["unconfirmed_candidates"] == []
        assert len(report["implementation_steps"]) == 5
        assert guide["assessment"]["difficulty"]["level"] != "Unknown"
        assert guide["assessment"]["engineering_effort"]["total_estimate"]["minimum"] > 0

        monkeypatch.setattr(main, "ENABLE_LIVE_RESEARCH", True)
        result = client.post("/api/integrations/research", json={"provider": "LinkedIN"})
        assert result.status_code == 200
        assert result.json()["cache_hit"]
