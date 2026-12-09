"""Exercise dynamic research across HTTP, source policy, SQLite and LangGraph."""

import importlib
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from app import main
from app.database import load_session_document_chunks
from app.guides.walkthrough import add_live_walkthrough
from app.rag import discovery, domain_registry, ingestion, retriever, scraper
from app.rag.sources import get_official_sources

workflow = importlib.import_module("app.agents.workflow")
PROVIDER = "orchard fixture"
SOURCE = "https://orchard.example.com/developers/oauth"
REDIRECT = "https://orchard.example.com/developers/oauth-v2"
DOCUMENT = (
    "Register an application in the developer portal and configure a redirect URI. "
    "Exchange the OAuth authorization code for an access token. "
    "Request the documents.read scope to access documents."
)


@pytest.fixture
def dynamic_research(monkeypatch):
    monkeypatch.setattr(main, "rate_limiter", main.RateLimiter())
    monkeypatch.setitem(main.RATE_LIMITS, "research", 12)
    monkeypatch.setattr(main, "ENABLE_LIVE_RESEARCH", True)
    monkeypatch.setattr(main, "ENABLE_SESSION_SOURCE_RESEARCH", True)
    monkeypatch.setattr(domain_registry, "validate_public_hostname", lambda hostname: ["93.184.216.34"])
    monkeypatch.setattr(discovery, "search_documentation", lambda *args, **kwargs: [
        {"url": SOURCE, "title": "Orchard OAuth developer documentation", "snippet": DOCUMENT}
    ])
    body = ((DOCUMENT + " ") * 12).encode()
    transport = Mock(return_value={
        "status": 200, "content_type": "text/plain", "charset": "utf-8",
        "body": body, "bytes_downloaded": len(body),
    })
    monkeypatch.setattr(scraper, "request_with_retries", transport)
    monkeypatch.setattr(ingestion, "embed_texts", lambda texts, **kwargs: [[0.1] * 384 for _ in texts])
    monkeypatch.setattr(retriever, "embed_query", lambda query: [0.1] * 384)

    def draft(provider, question, evidence):
        claims = [
            {"category": category, "statement": sentence, "evidence": [
                {"source_id": evidence[0]["source_id"], "quote": sentence}
            ]}
            for category, sentence in zip(
                ("app_registration", "oauth_flow", "permissions"), DOCUMENT.split(". ")
            )
        ]
        return {"provider": provider, "claims": claims, "unanswered_questions": []}

    monkeypatch.setattr(workflow, "generate_research", draft)
    monkeypatch.setattr(workflow, "verify_claims", lambda claims, evidence: [
        {**claim, "status": "SUPPORTED", "reason": "Controlled model output"} for claim in claims
    ])
    with TestClient(main.app) as client:
        yield client, transport


def create_session(client):
    response = client.post("/api/sessions", json={})
    assert response.status_code == 201
    return response.json()["session_id"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def research(client, token=None, *, consent=False, status=200):
    response = client.post(
        "/api/integrations/research",
        headers=auth(token) if token else {},
        json={"provider": PROVIDER, "max_recovery_attempts": 0, "acknowledge_external_processing": consent},
    )
    assert response.status_code == status, response.text
    if token:
        assert token not in response.text
    return response.json()


def confirm(client, token, urls, *, consent=True):
    return client.post("/api/sources/confirm", headers=auth(token), json={
        "provider": PROVIDER, "urls": urls, "acknowledge_external_processing": consent,
    })


def test_new_provider_guide_stays_private_through_revocation(dynamic_research):
    client, transport = dynamic_research
    public = research(client)
    assert public["report"]["status"] == "source_confirmation_required", public
    assert SOURCE in [candidate["url"] for candidate in public["source_confirmation"]["candidates"]]
    assert public["report"]["claims"] == []
    transport.assert_not_called()

    first, second = create_session(client), create_session(client)
    assert confirm(client, first, [SOURCE], consent=False).status_code == 400
    research(client, first, status=400)
    result = confirm(client, first, [SOURCE])
    assert result.status_code == 200
    assert result.json()["result"]["confirmed_count"] == 1

    private = research(client, first, consent=True)
    assert private["contains_session_evidence"], private
    assert private["publication_eligible"] is False
    report = private["report"]
    assert report["status"] == "partial"
    assert [step["title"] for step in report["implementation_steps"]] == [
        "Register the OAuth app", "Choose the OAuth scopes", "Connect an account",
    ]
    assert all(step["url"] == SOURCE for step in report["implementation_steps"])
    assert any("approval" in check or "review" in check for check in report["next_checks"])
    assert private["assessment"]["engineering_effort"]["total_estimate"]["minimum"] > 0
    assert {claim["category"] for claim in private["report"]["claims"] if claim["status"] == "SUPPORTED"} >= {
        "app_registration", "oauth_flow", "permissions",
    }
    stored = load_session_document_chunks(PROVIDER, first)
    assert stored and all(row["source_url"] == SOURCE for row in stored)
    assert load_session_document_chunks(PROVIDER, second) == []
    assert research(client, second, consent=True)["report"]["claims"] == []
    assert research(client)["report"]["claims"] == []
    assert client.get(f"/api/guides/{PROVIDER}").status_code == 404

    revoked = client.post("/api/sources/revoke", headers=auth(first), json={"provider": PROVIDER, "url": SOURCE})
    assert revoked.status_code == 200
    assert load_session_document_chunks(PROVIDER, first) == []
    assert research(client, first, consent=True)["report"]["claims"] == []


def test_unapproved_redirect_never_reaches_transport(dynamic_research):
    client, transport = dynamic_research
    token = create_session(client)
    assert confirm(client, token, [SOURCE]).json()["result"]["confirmed_count"] == 1
    transport.return_value = {"status": 302, "redirect": REDIRECT}

    result = research(client, token, consent=True)
    assert result["report"]["claims"] == []
    assert not result["report"].get("implementation_steps")
    assert [call.args[1]["url"] for call in transport.call_args_list] == [SOURCE]
    assert load_session_document_chunks(PROVIDER, token) == []


def test_public_live_guide_has_steps_when_only_core_requirements_verify(dynamic_research, monkeypatch):
    client, _ = dynamic_research
    monkeypatch.setitem(domain_registry.CURATED_OFFICIAL_DOMAINS, PROVIDER, {"orchard.example.com"})
    result = research(client)
    assert result["origin"] == "live"
    assert not result["cache_hit"]
    assert not result["contains_session_evidence"]
    assert result["report"]["status"] == "partial"
    assert len(result["report"]["implementation_steps"]) == 3
    assert result["report"]["next_checks"]
    assert client.get(f"/api/guides/{PROVIDER}").status_code == 404


def test_figma_oauth_docs_are_discoverable_on_a_library_cache_miss():
    urls = {source["url"] for source in get_official_sources("figma")}
    assert "https://developers.figma.com/docs/rest-api/oauth-apps/" in urls
    assert "https://developers.figma.com/docs/rest-api/scopes/" in urls


def test_supported_but_off_topic_claims_leave_the_setup_step_open():
    statements = (
        ("redirect_uri", "The provider uses the same API base URL for all endpoints."),
        ("security", "The provider publishes an OpenAPI specification for its SDKs."),
        ("oauth_flow", "Exchange the authorization code at the token endpoint."),
    )
    report = {
        "sources": [{"source_id": "S1", "source_url": SOURCE, "content": " ".join(text for _, text in statements)}],
        "claims": [
            {"category": category, "status": "SUPPORTED", "statement": text,
             "evidence": [{"source_id": "S1", "quote": text}]}
            for category, text in statements
        ],
    }
    add_live_walkthrough(report, None)
    assert [step["title"] for step in report["implementation_steps"]] == ["Connect an account"]
    assert any("redirect" in check for check in report["next_checks"])
    assert any("credential" in check for check in report["next_checks"])
