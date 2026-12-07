
from app.database import init_db
from app.agents.workflow import research_graph


DEFAULT_QUESTION = (
    "Generate a complete OAuth integration guide for "
    "an AI agent builder, including setup requirements, "
    "permissions, approval, effort and limitations."
)


def run_research(
    provider: str,
    question: str = DEFAULT_QUESTION,
    force_refresh: bool = False
) -> dict:

    provider = provider.strip().lower()
    question = question.strip()

    if not provider or len(provider) > 100:
        raise ValueError("Invalid provider name")

    if not question or len(question) > 2000:
        raise ValueError("Invalid research question")

    init_db()

    result = research_graph.invoke({
        "provider": provider,
        "question": question,
        "force_refresh": force_refresh,
        "errors": [],
        "trace": [],
        "evidence": [],
        "discovered_sources": [],
        "unconfirmed_candidates": []
    })

    return result["report"]
