
from datetime import datetime, timezone
from collections import Counter

from langgraph.graph import StateGraph, START, END

from app.agents.state import ResearchState
from app.agents.schemas import IntegrationReport

from app.agents.research_agent import generate_research
from app.agents.verification_agent import verify_claims

from app.database import SessionLocal, DocumentChunk

from app.rag.discovery import discover_sources
from app.rag.ingestion import ingest_provider
from app.rag.sources import get_sources
from app.rag.retriever import retrieve_documents
from app.agents.research_mode import is_full_guide
import logging

logger = logging.getLogger(__name__)


RESEARCH_QUERIES = [
    "OAuth app registration developer account setup",
    "authorization endpoint token exchange redirect URI PKCE",
    "OAuth scopes permissions access restrictions",
    "app review approval marketplace verification timeline",
    "access tokens refresh tokens security expiration",
    "API capabilities administrator user consent limitations",
    "setup effort prerequisites production requirements"
]


def add_trace(state: ResearchState, message: str):
    return state.get("trace", []) + [message]


def add_error(state: ResearchState, message: str):
    return state.get("errors", []) + [message]


# NODE 1: Check existing knowledge.

def identify_provider(state: ResearchState):

    provider = state["provider"].strip().lower()

    db = SessionLocal()

    try:
        count = db.query(DocumentChunk).filter(
            DocumentChunk.provider == provider
        ).count()

    finally:
        db.close()

    return {
        "provider": provider,
        "indexed_chunks": count,
        "trace": add_trace(
            state,
            f"Found {count} indexed chunks for {provider}"
        )
    }


# CONDITIONAL ROUTING

def route_provider(state: ResearchState):

    if state.get("force_refresh"):
        return "discover"

    if state.get("indexed_chunks", 0) > 0:
        return "retrieve"

    return "discover"


# NODE 2: Discover official documentation.

def discover_node(state: ResearchState):

    provider = state["provider"]

    result = discover_sources(provider)

    return {
        "discovered_sources": result["official_sources"],
        "unconfirmed_candidates": result[
            "unconfirmed_candidates"
        ],
        "errors": state.get("errors", []) + result["errors"],
        "trace": add_trace(
            state,
            "Live documentation discovery completed"
        )
    }


# NODE 3: Ingest discovered documentation.

def ingest_node(state: ResearchState):

    urls = [
        item["url"]
        for item in state.get("discovered_sources", [])
    ]

    if not urls and not get_sources(state["provider"]):
        return {
            "trace": add_trace(
                state,
                "No confirmed official sources available"
            )
        }

    result = ingest_provider(
        provider=state["provider"],
        discovered_urls=urls
    )

    failures = [
        f'{item["url"]}: {item.get("error", "Failed")}'
        for item in result.get("results", [])
        if item["status"] == "failed"
    ]

    return {
        "errors": state.get("errors", []) + failures,
        "trace": add_trace(
            state,
            f'Ingestion status: {result["status"]}'
        )
    }


# NODE 4: Retrieve relevant evidence.


def retrieve_node(state: ResearchState):

    provider = state["provider"]
    question = state["question"]

    full_guide = is_full_guide(question)

    if full_guide:
        queries = [question, *RESEARCH_QUERIES]
        limit = 16
        top_k = 2
    else:
        queries = [question]
        limit = 4
        top_k = 4

    unique_documents = {}

    for query in queries:

        documents = retrieve_documents(
            provider=provider,
            query=query,
            top_k=top_k
        )

        for document in documents:
            unique_documents[document["id"]] = document

    evidence = list(
        unique_documents.values()
    )[:limit]

    for index, document in enumerate(evidence, start=1):
        document["source_id"] = f"S{index}"

    mode = "full_guide" if full_guide else "focused"

    return {
        "evidence": evidence,
        "trace": add_trace(
            state,
            f"Retrieved {len(evidence)} evidence chunks "
            f"in {mode} mode"
        )
    }



def route_evidence(state: ResearchState):

    if state.get("evidence"):
        return "research"

    return "report"


# NODE 5: Research agent.

def research_node(state: ResearchState):

    try:
        print(
            f"[RESEARCH] Provider: {state['provider']}"
        )

        print(
            f"[RESEARCH] Evidence chunks: "
            f"{len(state.get('evidence', []))}"
        )

        draft = generate_research(
            provider=state["provider"],
            question=state["question"],
            evidence=state["evidence"]
        )

        print(
            f"[RESEARCH] Generated claims: "
            f"{len(draft['claims'])}"
        )

        return {
            "draft": draft,
            "trace": add_trace(
                state,
                f'Generated {len(draft["claims"])} claims'
            )
        }

    except Exception as exc:

        logger.exception("Research generation failed")

        return {
            "draft": {
                "claims": [],
                "unanswered_questions": [
                    "Structured research generation failed."
                ]
            },
            "errors": add_error(
                state,
                f"{type(exc).__name__}: {str(exc)}"
            ),
            "trace": add_trace(
                state,
                "Research generation failed safely"
            )
        }

# NODE 6: Verify each claim.

def verification_node(state: ResearchState):

    claims = state.get("draft", {}).get("claims", [])

    verified = verify_claims(
        claims,
        state.get("evidence", [])
    )

    return {
        "verified_claims": verified,
        "trace": add_trace(
            state,
            f"Evaluated {len(verified)} claims"
        )
    }


# NODE 7: Build final structured report.


def report_node(state: ResearchState):

    claims = state.get("verified_claims", [])
    evidence = state.get("evidence", [])
    full_guide = is_full_guide(state["question"])

    supported = [
        claim for claim in claims
        if claim["status"] == "SUPPORTED"
    ]

    counts = Counter(
        claim["status"] for claim in claims
    )

    # Only supported claims contribute to summary fields.

    setup_claims = [
        claim["statement"]
        for claim in supported
        if claim["category"] == "setup_effort"
    ]

    approval_claims = [
        claim["statement"]
        for claim in supported
        if claim["category"] == "approval_timeline"
    ]

    categories = {
        claim["category"] for claim in supported
    }

    # Difficulty is an engineering heuristic,
    # not a provider-stated fact.

    difficulty = "Unknown"

    if full_guide and {
        "app_registration",
        "oauth_flow",
        "permissions"
    }.issubset(categories):

        difficulty = "Moderate"

    # Preserve unanswered questions from the research agent.

    unanswered = list(
        state.get("draft", {}).get(
            "unanswered_questions", []
        )
    )

    # Guide-specific information should not be required
    # for focused questions.

    if full_guide:

        if not setup_claims:
            unanswered.append(
                "Provider-specific setup duration is unknown."
            )

        if not approval_claims:
            unanswered.append(
                "Provider-specific approval duration is unknown."
            )

        if "approval" not in categories:
            unanswered.append(
                "Approval requirements need further confirmation."
            )

        required_categories = {
            "app_registration": "App registration requirements",
            "oauth_flow": "OAuth authorization flow",
            "permissions": "Required permissions and scopes",
            "security": "Security requirements",
            "agent_capabilities": "Agent capabilities",
            "human_intervention": "Human intervention requirements"
        }

        for category, description in required_categories.items():

            if category not in categories:
                unanswered.append(
                    f"{description} need further confirmation."
                )

    # Remove duplicate unanswered questions.

    unanswered = list(dict.fromkeys(unanswered))

    # Determine final report status after checking coverage.

    if not evidence:

        status = (
            "source_confirmation_required"
            if state.get("unconfirmed_candidates")
            else "insufficient_evidence"
        )

    elif not claims:

        status = (
            "failed"
            if state.get("errors")
            else "insufficient_evidence"
        )

    elif (
        len(supported) != len(claims)
        or state.get("errors")
        or unanswered
    ):

        status = "partial"

    else:

        status = "completed"

    # Support rate is undefined when no claims exist.

    support_rate = (
        round(
            len(supported) / len(claims) * 100,
            1
        )
        if claims
        else None
    )

    mode = "full_guide" if full_guide else "focused"

    trace = add_trace(
        state,
        f"Structured report assembled in {mode} mode"
    )

    report = IntegrationReport(
        provider=state["provider"],
        question=state["question"],
        status=status,
        difficulty=difficulty,

        setup_estimate=(
            " ".join(setup_claims)
            if setup_claims
            else (
                "Unknown — no supporting duration found."
                if full_guide
                else "Not requested"
            )
        ),

        approval_estimate=(
            " ".join(approval_claims)
            if approval_claims
            else (
                "Unknown — no supporting timeline found."
                if full_guide
                else "Not requested"
            )
        ),

        claims=claims,
        sources=evidence,

        unconfirmed_candidates=state.get(
            "unconfirmed_candidates", []
        ),

        unanswered_questions=unanswered,

        errors=state.get("errors", []),

        verification_summary={
            "total_claims": len(claims),
            "supported": counts["SUPPORTED"],
            "partially_supported": counts[
                "PARTIALLY_SUPPORTED"
            ],
            "unverified": counts["UNVERIFIED"],
            "contradicted": counts["CONTRADICTED"],
            "support_rate": support_rate
        },

        workflow_trace=trace,

        generated_at=datetime.now(
            timezone.utc
        ).isoformat()
    )

    return {
        "report": report.model_dump(),
        "trace": trace
    }


# BUILD LANGGRAPH

builder = StateGraph(ResearchState)

builder.add_node("identify", identify_provider)
builder.add_node("discover", discover_node)
builder.add_node("ingest", ingest_node)
builder.add_node("retrieve", retrieve_node)
builder.add_node("research", research_node)
builder.add_node("verify", verification_node)
builder.add_node("report", report_node)

builder.add_edge(START, "identify")

builder.add_conditional_edges(
    "identify",
    route_provider,
    {
        "discover": "discover",
        "retrieve": "retrieve"
    }
)

builder.add_edge("discover", "ingest")
builder.add_edge("ingest", "retrieve")

builder.add_conditional_edges(
    "retrieve",
    route_evidence,
    {
        "research": "research",
        "report": "report"
    }
)

builder.add_edge("research", "verify")
builder.add_edge("verify", "report")
builder.add_edge("report", END)

research_graph = builder.compile()
