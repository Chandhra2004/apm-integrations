
import importlib
import json

from datetime import datetime, timedelta, timezone

import pytest

from app.agents.state import (
    create_research_state,
    mark_session_validated,
)

wf = importlib.import_module(
    "app.agents.workflow"
)

SESSION = "a" * 43


def future():

    return (
        datetime.now(timezone.utc)
        + timedelta(days=1)
    ).isoformat()


def official_evidence(
    identifier=1,
    category="oauth_flow",
):

    return {
        "id": identifier,

        "provider": "slack",

        "title": "Synthetic Slack documentation",

        "source_url": (
            "https://docs.slack.dev/authentication/"
            "installing-with-oauth/"
        ),

        "content": (
            "Applications use OAuth authorization "
            "to request access to Slack resources."
        ),

        "trust_status": "official",
        "storage_scope": "shared",

        "official": True,
        "publication_eligible": True,

        "retrieved_at": "2026-01-01T00:00:00+00:00",

        "retrieval_category": category,

        "score": 0.8,
    }


def private_evidence():

    return {
        "id": "session:1",
        "source_id": "S1",

        "provider": "slack",

        "title": "Synthetic private documentation",

        "source_url": "https://example.com/oauth",

        "content": (
            "Private documentation about OAuth access."
        ),

        "trust_status": "user_confirmed",
        "storage_scope": "session",

        "official": False,
        "publication_eligible": False,

        "retrieved_at": "2026-01-01T00:00:00+00:00",

        "expires_at": future(),

        "approval_confirmed_at": (
            "2026-01-01T00:00:00+00:00"
        ),
    }


def authorized_state():

    state = create_research_state(
        "slack",
        session_id=SESSION,
    )

    state.update(
        mark_session_validated(
            state,
            expires_at=future(),
        )
    )

    return state


def supported_claim(
    category="oauth_flow",
    source_id="S1",
):

    return {
        "category": category,

        "statement": (
            "Applications use OAuth authorization."
        ),

        "evidence": [
            {
                "source_id": source_id,

                "quote": (
                    "Applications use OAuth authorization"
                ),
            }
        ],

        "status": "SUPPORTED",

        "reason": "Synthetic test verification",
    }


@pytest.fixture
def mocked_components(monkeypatch):

    monkeypatch.setattr(
        wf,
        "init_db",
        lambda: None,
    )

    monkeypatch.setattr(
        wf,
        "count_shared_document_chunks",
        lambda provider, official_only=True: 10,
    )

    monkeypatch.setattr(
        wf,
        "count_session_document_chunks",
        lambda provider, session_id: 0,
    )

    monkeypatch.setattr(
        wf,
        "is_curated_official_source",
        lambda provider, url: True,
    )

    monkeypatch.setattr(
        wf,
        "discover_sources",
        lambda *args, **kwargs: {
            "status": "success",
            "errors": [],
        },
    )

    monkeypatch.setattr(
        wf,
        "resolve_sources",
        lambda *args, **kwargs: {
            "status": "success",

            "shared_sources": [
                {
                    "url": (
                        "https://docs.slack.dev/"
                        "authentication/installing-with-oauth/"
                    ),

                    "trust_status": "official",
                    "storage_scope": "shared",

                    "official": True,
                    "eligible_for_research": True,
                }
            ],

            "session_sources": [],
            "unconfirmed_candidates": [],
            "excluded_sources": [],
        },
    )

    monkeypatch.setattr(
        wf,
        "ingest_provider",
        lambda *args, **kwargs: {
            "status": "success",
            "results": [
                {
                    "status": "cached",
                    "cache_hit": True,
                    "chunks": 10,
                }
            ],
        },
    )

    monkeypatch.setattr(
        wf,
        "retrieve_documents",
        lambda *args, **kwargs: [
            official_evidence()
        ],
    )

    monkeypatch.setattr(
        wf.retrieval_module,
        "retrieve_category",
        lambda provider, category, **kwargs: [
            official_evidence(
                identifier=(
                    list(wf.RESEARCH_CATEGORIES)
                    .index(category) + 1
                ),
                category=category,
            )
        ],
        raising=False,
    )

    def fake_research(provider, question, evidence):

        category = "oauth_flow"

        if "[CATEGORY:" in question:

            category = (
                question.split("[CATEGORY:", 1)[1]
                .split("]", 1)[0]
            )

        return {
            "provider": provider,

            "claims": [
                supported_claim(
                    category,
                    evidence[0]["source_id"],
                )
            ],

            "unanswered_questions": [],
        }

    monkeypatch.setattr(
        wf,
        "generate_research",
        fake_research,
    )

    monkeypatch.setattr(
        wf,
        "verify_claims",
        lambda claims, evidence: claims,
    )


def test_graph_compiles():

    assert wf.research_graph is not None


def test_workflow_health():

    result = wf.get_workflow_health()

    assert result["session_aware"]
    assert result["publication_safe_mode"]
    assert not result["persistent_checkpoints"]


def test_legacy_initialization(mocked_components):

    result = wf.initialize_node({
        "provider": "slack",
        "question": "How does OAuth work?",
        "force_refresh": False,
        "errors": [],
        "trace": [],
    })

    assert result["workflow_status"] == "running"
    assert result["research_mode"] == "focused"


def test_publication_initialization(mocked_components):

    state = create_research_state(
        "slack",
        session_id=SESSION,
        publication_safe=True,
    )

    result = wf.initialize_node(state)

    assert result["session_id"] is None
    assert result["publication_safe"]


def test_pending_session_blocked():

    state = create_research_state(
        "slack",
        session_id=SESSION,
    )

    with pytest.raises(
        wf.WorkflowAuthorizationError
    ):

        wf.require_workflow_authorization(state)


def test_validated_session_context():

    state = authorized_state()

    assert (
        wf.require_workflow_authorization(state)
        == SESSION
    )


def test_publication_session_rejected():

    state = authorized_state()

    state["publication_safe"] = True

    with pytest.raises(
        wf.WorkflowAuthorizationError
    ):

        wf.require_workflow_authorization(state)


def test_official_evidence_allowed(mocked_components):

    state = create_research_state("slack")

    wf.validate_active_evidence(
        state,
        [official_evidence()],
    )


def test_removed_official_policy(monkeypatch):

    monkeypatch.setattr(
        wf,
        "is_curated_official_source",
        lambda *args: False,
    )

    state = create_research_state("slack")

    with pytest.raises(
        wf.WorkflowAuthorizationError
    ):

        wf.validate_active_evidence(
            state,
            [official_evidence()],
        )


def test_private_evidence_active(monkeypatch):

    state = authorized_state()

    evidence = private_evidence()

    monkeypatch.setattr(
        wf,
        "load_session_document_chunks",
        lambda *args, **kwargs: [evidence],
    )

    monkeypatch.setattr(
        wf,
        "get_source_decision",
        lambda *args: {
            "active": True,
            "trust_status": "user_confirmed",
            "expires_at": future(),

            "confirmed_at": (
                evidence["approval_confirmed_at"]
            ),
        },
    )

    wf.validate_active_evidence(
        state,
        [evidence],
    )


def test_revoked_private_evidence(monkeypatch):

    state = authorized_state()

    monkeypatch.setattr(
        wf,
        "load_session_document_chunks",
        lambda *args, **kwargs: [],
    )

    with pytest.raises(
        wf.WorkflowAuthorizationError
    ):

        wf.validate_active_evidence(
            state,
            [private_evidence()],
        )


def test_approval_generation_changed(monkeypatch):

    state = authorized_state()

    evidence = private_evidence()

    monkeypatch.setattr(
        wf,
        "load_session_document_chunks",
        lambda *args, **kwargs: [evidence],
    )

    monkeypatch.setattr(
        wf,
        "get_source_decision",
        lambda *args: {
            "active": True,
            "trust_status": "user_confirmed",
            "expires_at": future(),
            "confirmed_at": "different-generation",
        },
    )

    with pytest.raises(
        wf.WorkflowAuthorizationError
    ):

        wf.validate_active_evidence(
            state,
            [evidence],
        )


def test_evidence_deduplication():

    state = create_research_state("slack")

    evidence = official_evidence()

    result = wf.prepare_evidence(
        state,
        [evidence, dict(evidence)],
    )

    assert len(result) == 1
    assert result[0]["source_id"] == "S1"


def test_recovery_preserves_source_ids():

    state = create_research_state("slack")

    first = wf.prepare_evidence(
        state,
        [official_evidence(1)],
    )

    second = wf.prepare_evidence(
        state,
        [official_evidence(2)],
        existing=first,
        category="permissions",
    )

    assert second[0]["source_id"] == "S1"
    assert second[1]["source_id"] == "S2"


def test_legacy_evidence_excluded():

    state = create_research_state("slack")

    evidence = official_evidence()

    evidence["trust_status"] = "legacy_unverified"

    result = wf.prepare_evidence(
        state,
        [evidence],
    )

    assert result == []


def test_confirmation_route():

    state = create_research_state("slack")

    state["source_confirmation_required"] = True

    assert (
        wf.route_after_discover(state)
        == "confirmation"
    )


def test_cached_evidence_route():

    state = create_research_state("slack")

    state["indexed_chunks"] = 10

    assert (
        wf.route_after_discover(state)
        == "retrieve"
    )


def test_recovery_route():

    state = create_research_state("slack")

    state["evidence"] = [
        official_evidence()
    ]

    assert (
        wf.route_after_verify(state)
        == "recovery"
    )


def test_recovery_limit():

    state = create_research_state(
        "slack",
        max_recovery_attempts=2,
    )

    state["evidence"] = [
        official_evidence()
    ]

    state["recovery_attempts"] = 2

    assert (
        wf.route_after_verify(state)
        == "revalidate"
    )


def test_focused_research_no_recovery():

    state = create_research_state(
        "slack",
        "How does OAuth work?",
    )

    state["evidence"] = [
        official_evidence()
    ]

    assert (
        wf.route_after_verify(state)
        == "revalidate"
    )


def test_security_keyword_not_discarded():

    def old_retriever(provider, query):

        return []

    with pytest.raises(
        wf.WorkflowCompatibilityError
    ):

        wf.call_component(
            old_retriever,
            "slack",
            "OAuth",
            session_id=SESSION,
            required_keywords=["session_id"],
        )


def test_report_serialization():

    evidence = official_evidence()

    evidence["session_id"] = SESSION
    evidence["session_hash"] = "private-hash"
    evidence["embedding"] = [0.1, 0.2]

    result = wf.serialize_source(evidence)

    assert "session_id" not in result
    assert "session_hash" not in result
    assert "embedding" not in result


def test_focused_workflow(mocked_components):

    state = create_research_state(
        "slack",
        "How does OAuth work?",
    )

    report = wf.invoke_research_workflow(state)

    assert report["status"] == "completed"
    assert report["claims"]
    assert report["sources"]

    assert report["recovery_attempts"] == 0

    assert not report["contains_session_evidence"]


def test_full_workflow_recovery(mocked_components):

    state = create_research_state(
        "slack",
        max_recovery_attempts=2,
    )

    report = wf.invoke_research_workflow(state)

    assert report["recovery_attempts"] == 2

    assert (
        report["category_coverage"]
        ["missing_required_categories"]
        == []
    )

    assert report["status"] == "partial"


def test_publication_workflow(mocked_components):

    state = create_research_state(
        "slack",
        research_purpose="prebuilt_guide",
        max_recovery_attempts=2,
    )

    report = wf.invoke_research_workflow(state)

    assert report["publication_safe"]

    assert not report["contains_session_evidence"]

    assert all(
        source["trust_status"] == "official"
        for source in report["sources"]
    )


def test_unknown_provider_confirmation(
    mocked_components,
    monkeypatch,
):

    monkeypatch.setattr(
        wf,
        "count_shared_document_chunks",
        lambda *args, **kwargs: 0,
    )

    monkeypatch.setattr(
        wf,
        "resolve_sources",
        lambda *args, **kwargs: {
            "status": "source_confirmation_required",

            "shared_sources": [],
            "session_sources": [],

            "unconfirmed_candidates": [
                {
                    "url": "https://example.com/oauth",
                    "trust_status": "unconfirmed",
                }
            ],
        },
    )

    def forbidden_ingestion(*args, **kwargs):

        pytest.fail(
            "Unconfirmed source reached ingestion"
        )

    monkeypatch.setattr(
        wf,
        "ingest_provider",
        forbidden_ingestion,
    )

    state = create_research_state("unknownapp")

    report = wf.invoke_research_workflow(state)

    assert (
        report["status"]
        == "source_confirmation_required"
    )

    assert report["source_confirmation_required"]
    assert report["claims"] == []


def test_unauthorized_session_workflow(
    mocked_components,
):

    state = create_research_state(
        "slack",
        session_id=SESSION,
    )

    report = wf.invoke_research_workflow(state)

    assert report["status"] == "failed"
    assert report["claims"] == []
    assert SESSION not in json.dumps(report)


def test_legacy_graph_invocation(mocked_components):

    result = wf.research_graph.invoke({
        "provider": "slack",
        "question": "How does OAuth work?",
        "force_refresh": False,

        "errors": [],
        "trace": [],
        "evidence": [],
        "discovered_sources": [],
        "unconfirmed_candidates": [],
    })

    assert "report" in result
    assert result["report"]["provider"] == "slack"


def test_invalid_citation_downgraded(
    mocked_components,
):

    state = create_research_state("slack")

    evidence = official_evidence()
    evidence["source_id"] = "S1"

    claim = supported_claim(
        source_id="NONEXISTENT"
    )

    verified = wf.verify_draft_claims(
        state,
        [claim],
        [evidence],
    )

    assert verified[0]["status"] == "UNVERIFIED"
