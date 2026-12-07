
from mcp.server.fastmcp import FastMCP
from app.rag.retriever import retrieve_documents
from app.services.rag_service import answer_with_rag

from app.database import init_db, SessionLocal
from app.providers import seed_providers, search_providers, get_provider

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
    """Get the available OAuth documentation entry for a provider."""

    db = SessionLocal()
    try:
        provider = get_provider(db, provider_name)

        if not provider:
            return {
                "found": False,
                "message": f"{provider_name} is not in the provider library."
            }

        return {
            "found": True,
            "provider": provider.name,
            "category": provider.category,
            "description": provider.description,
            "official_documentation": provider.documentation_url,
            "guide_status": "Documentation entry only; detailed guide is planned."
        }
    finally:
        db.close()

@mcp.tool()
def research_provider(provider_name: str, question: str = "Explain the OAuth setup requirements.") -> dict:
    """Generate an evidence-grounded OAuth answer
    using indexed provider documentation."""

    return answer_with_rag(
        provider=provider_name,
        question=question
    )


@mcp.tool()
def search_documentation(
    provider_name: str,
    query: str
) -> list[dict]:
    """
    Search indexed official OAuth documentation
    and return relevant evidence.
    """

    return retrieve_documents(
        provider=provider_name,
        query=query,
        top_k=6
    )



if __name__ == "__main__":
    initialize()
    mcp.run(transport="stdio")




