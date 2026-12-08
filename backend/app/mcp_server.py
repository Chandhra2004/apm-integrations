"""Stdio MCP tools for OAuth guide lookup and session-scoped research."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import HTTPException
from mcp.server.fastmcp import FastMCP
from pydantic import Field, StrictBool

from app.database import SessionLocal, delete_session_document_chunks, init_db
from app.guides.repository import GuideRepositoryError, get_guide, list_guides
from app.guides.service import (
    GuideServiceError,
    get_provider_identity,
    research_integration,
    validate_cached_guide,
)
from app.main import (
    execute_discovery,
    final_session_check,
    load_public_guide,
    normalize_provider_or_error,
    research_capacity,
    safe_payload,
    validate_confirmation_access,
    validate_research_access,
)
from app.providers import search_providers, seed_providers
from app.rag.domain_registry import (
    confirm_sources,
    list_session_sources,
    normalize_source_url,
    reject_source,
    revoke_source,
)
from app.rag.retriever import retrieve_documents
from app.services.research_service import (
    DEFAULT_QUESTION,
    DEFAULT_SESSION_TTL_HOURS,
    MAX_SESSION_TTL_HOURS,
    authenticate_research_session,
    create_research_session,
    initialize_session_registry,
    revoke_research_session,
    run_research,
)

mcp = FastMCP("APM Integrations")

SourceUrl = Annotated[str, Field(min_length=1, max_length=2048)]
ProviderName = Annotated[str, Field(min_length=1, max_length=100)]
Question = Annotated[str, Field(min_length=1, max_length=2000)]


def initialize():
    init_db()
    initialize_session_registry()
    with SessionLocal() as db:
        seed_providers(db)


@contextmanager
def tool_policy() -> Iterator[None]:
    """Expose the same safe policy messages as the HTTP transport."""
    try:
        yield
    except HTTPException as exc:
        raise ValueError(exc.detail) from None


@mcp.tool()
def create_session(
    ttl_hours: Annotated[int, Field(ge=1, le=MAX_SESSION_TTL_HOURS, strict=True)] = DEFAULT_SESSION_TTL_HOURS,
) -> dict:
    """Issue an expiring private research token. Treat session_id as a credential."""
    return create_research_session(ttl_hours)


@mcp.tool()
def get_session(session_id: str) -> dict:
    """Check the supplied research session's status and expiry."""
    return safe_payload(authenticate_research_session(session_id, touch=False), session_id)


@mcp.tool()
def revoke_session(session_id: str) -> dict:
    """Revoke the supplied session and remove its stored evidence and source access."""
    return safe_payload(revoke_research_session(session_id), session_id)


@mcp.tool()
def search_integrations(query: str = "") -> list[dict]:
    """Search the APM Integrations provider library."""
    with SessionLocal() as db:
        return [
            {
                "name": provider.name,
                "category": provider.category,
                "description": provider.description,
                "documentation_url": provider.documentation_url,
            }
            for provider in search_providers(db, query)
        ]


@mcp.tool()
def get_oauth_guide(provider_name: ProviderName) -> dict:
    """Retrieve a publication-safe prebuilt guide, or research public sources on a cache miss."""
    with tool_policy():
        try:
            return load_public_guide(provider_name)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
        validate_research_access(None)
        with research_capacity():
            return safe_payload(research_integration(provider=provider_name))


@mcp.tool()
def search_documentation(provider_name: ProviderName, query: Question) -> list[dict]:
    """Retrieve relevant indexed official documentation."""
    return safe_payload(retrieve_documents(provider=provider_name, query=query, top_k=6))


@mcp.tool()
def discover_provider(
    provider_name: ProviderName,
    session_id: str | None = None,
    max_sources: Annotated[int, Field(ge=1, le=10, strict=True)] = 5,
) -> dict:
    """Find official sources and unconfirmed candidates. An optional token scopes source decisions."""
    with tool_policy():
        return execute_discovery(provider_name, max_sources, session_id)


@mcp.tool()
def confirm_provider_sources(
    provider_name: ProviderName,
    urls: Annotated[list[SourceUrl], Field(min_length=1, max_length=10)],
    session_id: str,
    ttl_days: Annotated[int, Field(ge=1, le=30, strict=True)] = 7,
    acknowledge_external_processing: StrictBool = False,
) -> dict:
    """After the user reviews exact URLs and consents to model processing, authorize those URLs for this session."""
    with tool_policy():
        validate_confirmation_access(session_id, acknowledge_external_processing)
        provider = normalize_provider_or_error(provider_name)
        exact_urls = list(dict.fromkeys(normalize_source_url(url) for url in urls))
        with research_capacity():
            result = confirm_sources(
                provider, exact_urls, session_id, ttl_days=ttl_days, require_active_session=True
            )
        final_session_check(session_id)
        return {
            "provider": provider,
            "confirmation_scope": "session",
            "official_verification": False,
            "result": safe_payload(result, session_id),
            "next_action": "retry_research",
        }


@mcp.tool()
def list_provider_sources(
    provider_name: ProviderName,
    session_id: str,
    include_rejected: bool = False,
    include_expired: bool = False,
) -> dict:
    """List source decisions belonging to the supplied session."""
    with tool_policy():
        final_session_check(session_id)
        provider = normalize_provider_or_error(provider_name)
        sources = list_session_sources(
            provider, session_id, include_rejected=include_rejected, include_expired=include_expired
        )
        final_session_check(session_id)
        return {"provider": provider, "scope": "session", "sources": safe_payload(sources, session_id)}


@mcp.tool()
def reject_provider_source(provider_name: ProviderName, url: SourceUrl, session_id: str) -> dict:
    """Reject an exact source URL and discard its evidence for this session."""
    with tool_policy():
        final_session_check(session_id)
        provider = normalize_provider_or_error(provider_name)
        exact_url = normalize_source_url(url)
        result = reject_source(provider, exact_url, session_id, require_active_session=True)
        delete_session_document_chunks(provider, session_id, source_url=exact_url)
        final_session_check(session_id)
        return {"status": "rejected", "provider": provider, "source": safe_payload(result, session_id)}


@mcp.tool()
def revoke_provider_source(provider_name: ProviderName, url: SourceUrl, session_id: str) -> dict:
    """Revoke an exact source approval and discard its evidence for this session."""
    with tool_policy():
        final_session_check(session_id)
        provider = normalize_provider_or_error(provider_name)
        exact_url = normalize_source_url(url)
        result = revoke_source(provider, exact_url, session_id)
        deleted = delete_session_document_chunks(provider, session_id, source_url=exact_url)
        final_session_check(session_id)
        return safe_payload(
            {"provider": provider, "source_url": exact_url, "result": result, "deleted_evidence": deleted},
            session_id,
        )


@mcp.tool()
def research_provider(
    provider_name: ProviderName,
    question: Question = DEFAULT_QUESTION,
    force_refresh: bool = False,
    session_id: str | None = None,
    acknowledge_external_processing: StrictBool = False,
) -> dict:
    """Generate a verified report. Private sources require a token and explicit processing consent."""
    with tool_policy():
        validate_research_access(session_id, acknowledge_external_processing)
        with research_capacity():
            result = run_research(
                provider=provider_name,
                question=question,
                force_refresh=force_refresh,
                session_id=session_id,
            )
        final_session_check(session_id)
        return safe_payload(result, session_id)


@mcp.tool()
def list_prebuilt_guides() -> list[dict]:
    """List publication-safe prebuilt integration guides without invoking the model."""
    return [
        entry
        for entry in list_guides(available_only=True)
        if get_cached_guide(entry["slug"]).get("cache_hit")
    ]


@mcp.tool()
def get_cached_guide(provider_name: ProviderName) -> dict:
    """Retrieve a publication-safe stored guide without invoking the model."""
    try:
        result = get_guide(provider_name)
        validate_cached_guide(result["guide"], get_provider_identity(provider_name))
        return safe_payload(result)
    except (GuideRepositoryError, GuideServiceError):
        return {"status": "unavailable", "provider": provider_name}


if __name__ == "__main__":
    initialize()
    mcp.run(transport="stdio")
