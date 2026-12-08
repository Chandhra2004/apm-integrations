
import json

from datetime import datetime, timedelta, timezone

import pytest

from app.agents.state import (
    ResearchState,
    RESEARCH_CATEGORIES,
    REQUIRED_GUIDE_CATEGORIES,
    InvalidResearchState,
    ResearchAuthorizationError,
    PublicationPolicyError,
    create_research_state,
    mark_session_validated,
    invalidate_session_authorization,
    can_use_session_sources,
    get_authorized_session_id,
    summarize_evidence,
    summarize_verification,
    calculate_category_coverage,
    build_source_confirmation_state,
    validate_evidence_policy,
    evaluate_publication_policy,
    append_workflow_trace,
    append_research_error,
    refresh_derived_state,
    finalize_research_state,
    get_state_diagnostics,
    validate_research_state,
)


SESSION = "a" * 43


def future():

    return (
        datetime.now(timezone.utc)
        + timedelta(days=1)
    ).isoformat()


def expired():

    return (
        datetime.now(timezone.utc)
        - timedelta(days=1)
    ).isoformat()


def official_evidence(
    identifier=1,
    category="oauth_flow",
):

    return {
        "id": identifier,
        "chunk_id": f"shared:{identifier}",
        "source_id": f"S{identifier}",

        "provider": "slack",

        "source_url": (
            "https://docs.slack.dev/authentication/"
            "installing-with-oauth/"
        ),

        "content": "Synthetic official OAuth evidence.",

        "trust_status": "official",
        "storage_scope": "shared",

        "official": True,
        "publication_eligible": True,

        "retrieval_category": category,
    }


def session_evidence():

    return {
        "id": "session:1",
        "chunk_id": "session:1",
        "source_id": "S2",

        "provider": "slack",

        "source_url": "https://example.com/oauth",

        "content": "Synthetic private evidence.",

        "trust_status": "user_confirmed",
        "storage_scope": "session",

        "official": False,
        "publication_eligible": False,

        "expires_at": future(),

        "retrieval_category": "permissions",
    }


def authorized_state():

    state = create_research_state(
        "slack",
        session_id=SESSION,
    )

    # Simulate trusted server authentication.
    # This is not real session authentication.

    state.update(
        mark_session_validated(state)
    )

    return state


def test_default_state():

    state = create_research_state("slack")

    assert state["provider"] == "slack"
    assert state["workflow_status"] == "initialized"
    assert state["evidence"] == []
    assert state["errors"] == []


def test_backward_compatibility():

    state = create_research_state("slack")

    required = {
        "provider",
        "question",
        "force_refresh",
        "indexed_chunks",
        "discovered_sources",
        "unconfirmed_candidates",
        "evidence",
        "verified_claims",
        "draft",
        "report",
        "errors",
        "trace",
    }

    assert required.issubset(state)


def test_full_guide_mode():

    state = create_research_state("slack")

    assert state["research_mode"] == "full_guide"
    assert len(state["requested_categories"]) == 11


def test_focused_mode():

    state = create_research_state(
        "slack",
        "How does PKCE work?",
    )

    assert state["research_mode"] == "focused"


def test_empty_question():

    with pytest.raises(InvalidResearchState):

        create_research_state("slack", " ")


def test_independent_states():

    first = create_research_state("slack")
    second = create_research_state("slack")

    first["errors"].append("Test")

    assert second["errors"] == []
    assert first["research_id"] != second["research_id"]


def test_session_denied_by_default():

    state = create_research_state(
        "slack",
        session_id=SESSION,
    )

    assert not can_use_session_sources(state)
    assert get_authorized_session_id(state) is None


def test_validated_session():

    state = authorized_state()

    assert can_use_session_sources(state)
    assert get_authorized_session_id(state) == SESSION


def test_expired_session():

    state = authorized_state()

    state["authorization"]["expires_at"] = expired()

    assert not can_use_session_sources(state)


def test_publication_removes_session():

    state = create_research_state(
        "slack",
        session_id=SESSION,
        publication_safe=True,
    )

    assert state["session_id"] is None
    assert not state["session_enabled"]


def test_prebuilt_publication_mode():

    state = create_research_state(
        "slack",
        research_purpose="prebuilt_guide",
    )

    assert state["publication_safe"]


def test_publication_blocks_session_validation():

    state = create_research_state(
        "slack",
        publication_safe=True,
    )

    with pytest.raises(ResearchAuthorizationError):

        mark_session_validated(state)


def test_official_evidence_summary():

    result = summarize_evidence([
        official_evidence()
    ])

    assert result["official_chunks"] == 1
    assert result["publication_safe"]


def test_mixed_evidence_summary():

    result = summarize_evidence([
        official_evidence(),
        session_evidence(),
    ])

    assert result["official_chunks"] == 1
    assert result["session_chunks"] == 1
    assert not result["publication_safe"]


def test_legacy_evidence_rejected():

    evidence = official_evidence()

    evidence["trust_status"] = "legacy_unverified"

    result = summarize_evidence([evidence])

    assert result["invalid_chunks"] == 1


def test_private_evidence_requires_authorization():

    state = create_research_state("slack")

    with pytest.raises(ResearchAuthorizationError):

        validate_evidence_policy(
            state,
            [session_evidence()],
        )


def test_authorized_private_evidence_metadata():

    validate_evidence_policy(
        authorized_state(),
        [session_evidence()],
    )


def test_expired_private_evidence():

    evidence = session_evidence()

    evidence["expires_at"] = expired()

    with pytest.raises(ResearchAuthorizationError):

        validate_evidence_policy(
            authorized_state(),
            [evidence],
        )


def test_publication_blocks_private_evidence():

    state = create_research_state(
        "slack",
        publication_safe=True,
    )

    with pytest.raises(PublicationPolicyError):

        validate_evidence_policy(
            state,
            [session_evidence()],
        )


def test_wrong_provider():

    state = create_research_state("github")

    with pytest.raises(ResearchAuthorizationError):

        validate_evidence_policy(
            state,
            [official_evidence()],
        )


def test_confirmation_required():

    result = build_source_confirmation_state(
        unconfirmed_candidates=[
            {
                "url": "https://example.com/oauth",
                "trust_status": "unconfirmed",
            }
        ]
    )

    assert result["required"]
    assert result["status"] == "required"


def test_official_source_continuation():

    result = build_source_confirmation_state(
        official_sources=[
            {
                "url": "https://docs.slack.dev/",
                "trust_status": "official",
                "official": True,
                "eligible_for_research": True,
            }
        ]
    )

    assert not result["required"]
    assert result["can_continue_without_confirmation"]


def test_confirmed_sources_require_session():

    result = build_source_confirmation_state(
        confirmed_sources=[
            {
                "trust_status": "user_confirmed",
                "eligible_for_research": True,
                "expires_at": future(),
            }
        ],
        session_authorized=False,
    )

    assert result["confirmed_count"] == 0


def test_expired_confirmation():

    result = build_source_confirmation_state(
        confirmed_sources=[
            {
                "trust_status": "user_confirmed",
                "eligible_for_research": True,
                "expires_at": expired(),
            }
        ],
        session_authorized=True,
    )

    assert result["confirmed_count"] == 0
    assert result["expired_count"] == 1


def test_category_coverage():

    result = calculate_category_coverage(
        [official_evidence()],
        [
            {
                "category": "oauth_flow",
                "status": "SUPPORTED",
            }
        ],
        ["oauth_flow", "permissions"],
        ["oauth_flow", "permissions"],
    )

    assert result["retrieval_coverage_percent"] == 50
    assert result["verified_coverage_percent"] == 50

    assert result["missing_required_categories"] == [
        "permissions"
    ]


def test_duplicate_category_evidence():

    evidence = official_evidence()

    result = calculate_category_coverage(
        [evidence, dict(evidence)],
        [],
        ["oauth_flow"],
    )

    assert result["retrieval_counts"]["oauth_flow"] == 1


def test_verification_summary():

    result = summarize_verification([
        {"status": "SUPPORTED"},
        {"status": "SUPPORTED"},
        {"status": "UNVERIFIED"},
        {"status": "CONTRADICTED"},
    ])

    assert result["total_claims"] == 4
    assert result["supported_claims"] == 2
    assert result["support_rate"] == 50


def test_workflow_trace():

    state = create_research_state("slack")

    updates = append_workflow_trace(
        state,
        "retrieve",
        "completed",
        "Evidence retrieved",
        metrics={"retrieved_chunks": 6},
    )

    assert len(updates["trace"]) == 1
    assert len(updates["workflow_trace"]) == 1


def test_sensitive_trace_metrics():

    state = authorized_state()

    updates = append_workflow_trace(
        state,
        "retrieve",
        "completed",
        "Retrieval completed",
        metrics={
            "retrieved_chunks": 6,
            "session_id": SESSION,
            "api_key": "synthetic-secret",
        },
    )

    assert updates["workflow_trace"][0]["metrics"] == {
        "retrieved_chunks": 6
    }


def test_session_token_redaction():

    state = authorized_state()

    updates = append_workflow_trace(
        state,
        "authorize",
        "completed",
        f"Session {SESSION}",
    )

    assert SESSION not in json.dumps(updates)


def test_recoverable_error():

    state = create_research_state("slack")

    updates = append_research_error(
        state,
        node="discover",
        code="SEARCH_FAILED",
        message="Search temporarily unavailable",
        retryable=True,
    )

    assert len(updates["errors"]) == 1

    assert updates["structured_errors"][0]["retryable"]


def test_terminal_error():

    state = create_research_state("slack")

    updates = append_research_error(
        state,
        node="authorize",
        code="ACCESS_DENIED",
        message="Access denied",
        severity="critical",
        recoverable=False,
    )

    assert updates["workflow_status"] == "failed"
    assert not updates["publication_eligible"]


def test_revocation_clears_private_report():

    state = authorized_state()

    state["evidence"] = [session_evidence()]
    state["draft"] = {"private": "draft"}
    state["report"] = {"private": "report"}

    state.update(
        invalidate_session_authorization(
            state,
            status="revoked",
        )
    )

    assert state["session_id"] is None
    assert state["evidence"] == []
    assert state["draft"] == {}
    assert state["report"] == {}
    assert state["workflow_status"] == "failed"


def test_live_research_not_publishable():

    state = create_research_state("slack")

    state["evidence"] = [official_evidence()]
    state["workflow_status"] = "completed"

    result = evaluate_publication_policy(state)

    assert not result["publication_eligible"]


def test_missing_required_categories():

    state = create_research_state(
        "slack",
        publication_safe=True,
    )

    state["evidence"] = [official_evidence()]

    state["verified_claims"] = [
        {
            "category": "oauth_flow",
            "status": "SUPPORTED",
        }
    ]

    state["workflow_status"] = "completed"

    assert not evaluate_publication_policy(
        state
    )["publication_eligible"]


def test_preliminary_publication_policy():

    state = create_research_state(
        "slack",
        research_purpose="prebuilt_guide",
    )

    state["evidence"] = [
        official_evidence(index, category)
        for index, category in enumerate(
            REQUIRED_GUIDE_CATEGORIES,
            start=1,
        )
    ]

    state["verified_claims"] = [
        {
            "category": category,
            "status": "SUPPORTED",
        }
        for category in REQUIRED_GUIDE_CATEGORIES
    ]

    state["workflow_status"] = "completed"

    # Metadata policy only, not citation verification.

    assert evaluate_publication_policy(
        state
    )["publication_eligible"]


def test_derived_state():

    state = create_research_state("slack")

    state["evidence"] = [official_evidence()]

    updates = refresh_derived_state(state)

    assert updates["evidence_summary"]["official_chunks"] == 1


def test_diagnostics_do_not_expose_private_content():

    state = authorized_state()

    state["evidence"] = [session_evidence()]

    result = json.dumps(
        get_state_diagnostics(state)
    )

    assert SESSION not in result
    assert "Synthetic private evidence" not in result


def test_validate_state():

    validate_research_state(
        create_research_state("slack")
    )


def test_finalize_partial_research():

    state = create_research_state("slack")

    state["evidence"] = [official_evidence()]

    result = finalize_research_state(
        state,
        "partial",
    )

    assert result["workflow_status"] == "partial"
    assert result["completed_at"] is not None


def test_failed_research_cannot_be_completed():

    state = create_research_state("slack")

    state["workflow_status"] = "failed"

    with pytest.raises(InvalidResearchState):

        finalize_research_state(
            state,
            "completed",
        )


def test_langgraph_integration():

    from langgraph.graph import StateGraph, START, END

    def sample_node(state):

        return append_workflow_trace(
            state,
            "sample",
            "completed",
            "Integration test passed",
        )

    graph = StateGraph(ResearchState)

    graph.add_node("sample", sample_node)

    graph.add_edge(START, "sample")
    graph.add_edge("sample", END)

    compiled = graph.compile()

    result = compiled.invoke(
        create_research_state("slack")
    )

    assert result["provider"] == "slack"
    assert len(result["workflow_trace"]) == 1
