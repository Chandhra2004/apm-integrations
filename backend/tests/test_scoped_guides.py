from fastapi.testclient import TestClient
import pytest

from app import main
from app.guides.registry import list_prebuilt_providers
from app.guides.repository import load_guide
from app.guides.service import GuideCachePolicyError, get_provider_identity, validate_cached_guide


@pytest.fixture(scope="module")
def guide_client():
    with TestClient(main.app) as client:
        yield client


@pytest.mark.parametrize("provider", [item["slug"] for item in list_prebuilt_providers()])
def test_prebuilt_guide_has_a_complete_scoped_walkthrough(guide_client, provider):
    response = guide_client.get(f"/api/guides/{provider}")
    assert response.status_code == 200
    data = response.json()
    report = data["report"]
    assert data["cache_hit"]
    assert report["status"] == "completed"
    assert report["guide_scope"]
    assert len(report["implementation_steps"]) == 5
    assert report["unconfirmed_candidates"] == []
    assert data["assessment"]["difficulty"]["level"] in {"Easy", "Moderate", "Hard"}
    estimate = data["assessment"]["engineering_effort"]["total_estimate"]
    assert 0 < estimate["minimum"] <= estimate["maximum"]


@pytest.mark.parametrize(("name", "expected"), [("Telegram Bot API", "telegram"), ("Jira Cloud", "jira"), ("Spotify Web API", "spotify")])
def test_new_guide_aliases_resolve_without_live_research(guide_client, name, expected):
    response = guide_client.get(f"/api/guides/{name}")
    assert response.status_code == 200
    assert response.json()["provider"] == expected


def test_curated_difficulty_rejects_an_unmatched_quotation():
    guide = load_guide("jira").model_dump(mode="json")
    guide["assessment"]["difficulty"]["factors"][0]["evidence"][0]["quote"] = "This sentence was never part of the documentation."
    with pytest.raises(GuideCachePolicyError, match="inconsistent evidence"):
        validate_cached_guide(guide, get_provider_identity("jira"))
