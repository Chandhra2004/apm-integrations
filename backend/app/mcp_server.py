
from mcp.server.fastmcp import FastMCP
from app.database import init_db, SessionLocal
from app.providers import (seed_providers,search_providers,get_provider)
from app.guides.repository import (list_guides,get_guide,GuideRepositoryError,)
from app.guides.service import research_integration
from app.rag.retriever import retrieve_documents
from app.rag.discovery import discover_sources

from app.services.research_service import (
    run_research,
    DEFAULT_QUESTION
)


mcp = FastMCP("APM Integrations")


def initialize():

    init_db()

    db = SessionLocal()

    try:
        seed_providers(db)
    finally:
        db.close()


@mcp.tool()
def search_integrations(query: str = "") -> list[dict]:
    """Search the APM Integrations provider library."""

    db = SessionLocal()

    try:
        providers = search_providers(db, query)

        return [
            {
                "name": p.name,
                "category": p.category,
                "description": p.description,
                "documentation_url": p.documentation_url
            }
            for p in providers
        ]

    finally:
        db.close()


@mcp.tool()
def get_oauth_guide(provider_name: str) -> dict:
    """
    Retrieve a prebuilt OAuth integration guide.
    If unavailable, perform live research.
    """

    return research_integration(
        provider=provider_name
    )


@mcp.tool()
def search_documentation(
    provider_name: str,
    query: str
) -> list[dict]:
    """
    Retrieve relevant indexed official documentation.
    """

    return retrieve_documents(
        provider=provider_name,
        query=query,
        top_k=6
    )


@mcp.tool()
def discover_provider(provider_name: str) -> dict:
    """
    Discover official documentation and identify
    unconfirmed candidate sources.
    """

    return discover_sources(provider_name)


@mcp.tool()
def research_provider(
    provider_name: str,
    question: str = DEFAULT_QUESTION,
    force_refresh: bool = False
) -> dict:
    """
    Execute the LangGraph OAuth research workflow.
    Includes discovery, retrieval, research,
    evidence verification and report generation.
    """

    return run_research(
        provider=provider_name,
        question=question,
        force_refresh=force_refresh
    )

@mcp.tool()
def list_prebuilt_guides() -> list[dict]:
    """
    List available validated integration guides.
    Does not consume inference tokens.
    """

    return list_guides(
        available_only=True
    )


@mcp.tool()
def get_cached_guide(provider_name: str) -> dict:
    """
    Retrieve a stored integration guide without
    invoking the research model.
    """

    try:
        return get_guide(provider_name)

    except GuideRepositoryError:
        return {
            "status": "unavailable",
            "provider": provider_name,
        }

if __name__ == "__main__":
    initialize()
    mcp.run(transport="stdio")
