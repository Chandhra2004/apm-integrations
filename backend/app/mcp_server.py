
from mcp.server.fastmcp import FastMCP

from app.database import init_db, SessionLocal

from app.providers import (
    seed_providers,
    search_providers,
    get_provider
)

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
    Generate a structured OAuth integration guide
    with claim-level evidence verification.
    """

    return run_research(
        provider=provider_name,
        question=DEFAULT_QUESTION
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


if __name__ == "__main__":
    initialize()
    mcp.run(transport="stdio")
