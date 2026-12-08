"""Exercise the MCP policy boundary without network or model calls."""

import json
import os
from pathlib import Path
import sys
from unittest.mock import Mock

import anyio
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import pytest

from app import main, mcp_server as server
from app.rag import domain_registry
from app.services.research_service import SessionAuthenticationError


PROVIDER = "mcp fixture service"
SOURCE = "https://example.com/docs/oauth"


@pytest.fixture
def session_pair(monkeypatch):
    monkeypatch.setattr(main, "ENABLE_SESSION_SOURCE_RESEARCH", True)
    monkeypatch.setattr(main, "ENABLE_LIVE_RESEARCH", True)
    monkeypatch.setattr(domain_registry, "validate_public_hostname", lambda host: ["93.184.216.34"])
    first = server.create_session()["session_id"]
    second = server.create_session()["session_id"]
    yield first, second
    for token in (first, second):
        try:
            server.revoke_session(token)
        except SessionAuthenticationError:
            pass


def test_source_decisions_require_consent_and_stay_in_the_issuing_session(session_pair):
    first, second = session_pair
    assert server.get_session(first)["authenticated"]
    assert first not in json.dumps(server.get_session(first))

    with pytest.raises(ValueError, match="acknowledgment required"):
        server.confirm_provider_sources(PROVIDER, [SOURCE], first)

    confirmation = server.confirm_provider_sources(
        PROVIDER, [SOURCE, SOURCE], first, acknowledge_external_processing=True
    )
    assert confirmation["official_verification"] is False
    assert first not in json.dumps(confirmation)
    assert len(server.list_provider_sources(PROVIDER, first)["sources"]) == 1
    assert server.list_provider_sources(PROVIDER, second)["sources"] == []

    server.reject_provider_source(PROVIDER, SOURCE, second)
    assert server.list_provider_sources(PROVIDER, second)["sources"] == []
    assert len(server.list_provider_sources(PROVIDER, second, include_rejected=True)["sources"]) == 1
    assert len(server.list_provider_sources(PROVIDER, first)["sources"]) == 1

    server.revoke_provider_source(PROVIDER, SOURCE, first)
    assert server.list_provider_sources(PROVIDER, first)["sources"] == []
    assert server.revoke_session(second)["status"] == "revoked"
    with pytest.raises(SessionAuthenticationError):
        server.list_provider_sources(PROVIDER, second)


def test_fastapi_and_mcp_share_session_and_publication_policy(session_pair):
    first, second = session_pair
    headers = {"Authorization": f"Bearer {first}"}
    with TestClient(main.app) as client:
        result = client.post(
            "/api/sources/confirm",
            headers=headers,
            json={"provider": PROVIDER, "urls": [SOURCE], "acknowledge_external_processing": True},
        )
        assert result.status_code == 200
        assert first not in result.text
        assert server.list_provider_sources(PROVIDER, first)["sources"]
        assert server.list_provider_sources(PROVIDER, second)["sources"] == []

        server.revoke_session(first)
        response = client.get("/api/sessions/me", headers=headers)
        assert response.status_code == 401
        assert first not in response.text

        result = client.get("/api/guides/dropbox")
        assert result.status_code == 200
        assert result.json()["report"] == server.get_oauth_guide("Dropbox")["report"]


def test_revocation_during_source_confirmation_leaves_no_approval(session_pair, monkeypatch):
    first, _ = session_pair

    def revoke_during_dns(hostname):
        server.revoke_session(first)
        return ["93.184.216.34"]

    monkeypatch.setattr(domain_registry, "validate_public_hostname", revoke_during_dns)
    with pytest.raises(SessionAuthenticationError):
        server.confirm_provider_sources(PROVIDER, [SOURCE], first, acknowledge_external_processing=True)
    assert domain_registry.get_source_decision(PROVIDER, SOURCE, first) is None


def test_discovery_authorizes_before_work_and_redacts_tokens(session_pair, monkeypatch):
    first, _ = session_pair
    discovery = Mock(return_value={"session_hash": "private", "note": first})
    monkeypatch.setattr(main, "discover_sources", discovery)

    with pytest.raises(SessionAuthenticationError):
        server.discover_provider(PROVIDER, session_id="unissued")
    discovery.assert_not_called()
    assert server.discover_provider(PROVIDER, session_id=first) == {"note": "[REDACTED]"}
    discovery.assert_called_once_with(PROVIDER, max_sources=5, session_id=first)


def test_research_preserves_legacy_result_and_enforces_processing_policy(session_pair, monkeypatch):
    first, _ = session_pair
    research = Mock(return_value={"status": "completed", "session_id": first, "echo": first})
    monkeypatch.setattr(server, "run_research", research)

    with pytest.raises(ValueError, match="external model processing"):
        server.research_provider(PROVIDER, session_id=first)
    monkeypatch.setattr(main, "ENABLE_SESSION_SOURCE_RESEARCH", False)
    with pytest.raises(ValueError, match="disabled"):
        server.research_provider(PROVIDER, session_id=first, acknowledge_external_processing=True)
    research.assert_not_called()

    monkeypatch.setattr(main, "ENABLE_SESSION_SOURCE_RESEARCH", True)
    report = server.research_provider(PROVIDER, "Which scopes?", True, first, True)
    assert report == {"status": "completed", "echo": "[REDACTED]"}
    research.assert_called_once_with(
        provider=PROVIDER, question="Which scopes?", force_refresh=True, session_id=first
    )

    research.reset_mock(return_value=True)
    research.return_value = {"status": "partial", "claims": []}
    assert server.research_provider(PROVIDER, "Which scopes?", True) == research.return_value
    assert research.call_args.kwargs["session_id"] is None


def test_session_revoked_during_research_cannot_receive_result(session_pair, monkeypatch):
    first, _ = session_pair

    def revoke_while_running(**kwargs):
        server.revoke_session(kwargs["session_id"])
        return {"status": "completed", "private_evidence": "must not be returned"}

    monkeypatch.setattr(server, "run_research", revoke_while_running)
    with pytest.raises(SessionAuthenticationError):
        server.research_provider(PROVIDER, session_id=first, acknowledge_external_processing=True)


def test_prebuilt_guides_use_publication_policy_and_offline_cache(monkeypatch):
    monkeypatch.setattr(main, "ENABLE_LIVE_RESEARCH", False)
    live = Mock(side_effect=AssertionError("live research must stay disabled"))
    monkeypatch.setattr(server, "research_integration", live)
    assert server.get_oauth_guide("Dropbox")["cache_hit"]
    assert server.get_cached_guide("Dropbox")["guide"]["report"]["sources"]
    assert len(server.list_prebuilt_guides()) == 12
    assert server.get_cached_guide(PROVIDER)["status"] == "unavailable"
    with pytest.raises(ValueError, match="Live research is currently disabled"):
        server.get_oauth_guide(PROVIDER)
    live.assert_not_called()

    original_get_guide = server.get_guide

    def with_private_evidence(name):
        result = original_get_guide(name)
        result["guide"]["report"]["contains_session_evidence"] = True
        return result

    monkeypatch.setattr(server, "get_guide", with_private_evidence)
    assert server.get_cached_guide("Dropbox")["status"] == "unavailable"


def tool_result(result):
    assert not result.isError, result.content
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def test_mcp_stdio_contract(tmp_path):
    async def verify():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp_server"],
            cwd=str(Path(__file__).resolve().parents[1]),
            env={
                **os.environ,
                "APM_DATABASE_PATH": str(tmp_path / "stdio.db"),
                "ENABLE_LIVE_RESEARCH": "false",
                "NVIDIA_API_KEY": " ",
                "HF_HUB_OFFLINE": "1",
            },
        )
        with anyio.fail_after(90):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as client:
                    await client.initialize()
                    tools = {tool.name for tool in (await client.list_tools()).tools}
                    assert tools == {
                        "create_session", "get_session", "revoke_session", "search_integrations",
                        "get_oauth_guide", "search_documentation", "discover_provider",
                        "confirm_provider_sources", "list_provider_sources", "reject_provider_source",
                        "revoke_provider_source", "research_provider", "list_prebuilt_guides",
                        "get_cached_guide",
                    }
                    result = await client.call_tool("get_cached_guide", {"provider_name": "Dropbox"})
                    assert tool_result(result)["cache_hit"]
                    result = await client.call_tool("create_session", {"ttl_hours": 1})
                    token = tool_result(result)["session_id"]
                    result = await client.call_tool("get_session", {"session_id": token})
                    assert tool_result(result)["active"]
                    assert token not in result.model_dump_json()
                    result = await client.call_tool("revoke_session", {"session_id": token})
                    assert tool_result(result)["status"] == "revoked"
                    result = await client.call_tool("get_session", {"session_id": token})
                    assert result.isError
                    assert token not in result.model_dump_json()

    anyio.run(verify)
