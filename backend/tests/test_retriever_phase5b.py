
from unittest.mock import patch

import numpy as np
import pytest

from app.rag.retriever import (
    CATEGORY_QUERIES,
    InvalidRetrievalRequest,
    RetrievalAuthorizationError,
    validate_query,
    normalize_category,
    calculate_oauth_relevance,
    calculate_query_relevance,
    calculate_category_relevance,
    calculate_boilerplate_ratio,
    is_boilerplate_chunk,
    contains_term,
    rank_candidate,
    deduplicate_candidates,
    select_diverse_evidence,
    is_publication_safe,
    is_valid_candidate,
    get_category_query,
    retrieve_documents,
    retrieve_category,
    retrieve_publication_evidence,
    retrieve_with_diagnostics,
    prepare_research_evidence,
)


SESSION = "a" * 43

URL = "https://docs.slack.dev/authentication/oauth/"


def make_candidate(
    identifier=1,
    content=None,
    url=URL,
    score=0.8,
    official=True,
):

    scope = (
        "shared"
        if official
        else "session"
    )

    return {
        "id": (
            identifier
            if official
            else f"session:{identifier}"
        ),
        "chunk_id": f"{scope}:{identifier}",
        "provider": "slack",
        "title": "OAuth documentation",
        "source_url": url,
        "content": (
            content
            or (
                "Configure OAuth authorization code flow "
                "using a client ID, client secret, redirect "
                "URI and access token."
            )
        ),
        "chunk_index": identifier,
        "retrieved_at": "2026-12-08T00:00:00+00:00",
        "score": score,
        "official": official,
        "storage_scope": scope,
        "trust_status": (
            "official"
            if official
            else "user_confirmed"
        ),
        "publication_eligible": official,
    }


def fake_revalidation(
    candidates,
    provider,
    session_id,
    top_k,
):

    return candidates[:top_k]


def test_query_validation():

    assert validate_query(
        "  OAuth setup  "
    ) == "OAuth setup"


def test_empty_query_rejected():

    with pytest.raises(
        InvalidRetrievalRequest
    ):

        validate_query("   ")


def test_long_query_rejected():

    with pytest.raises(
        InvalidRetrievalRequest
    ):

        validate_query("x" * 2001)


def test_category_normalization():

    assert normalize_category(
        "OAuth Flow"
    ) == "oauth_flow"


def test_invalid_category():

    with pytest.raises(
        InvalidRetrievalRequest
    ):

        normalize_category("invalid")


def test_category_count():

    assert len(CATEGORY_QUERIES) == 11


def test_word_boundary_matching():

    assert contains_term(
        "oauth scope permissions",
        "scope",
    )

    assert not contains_term(
        "telescope",
        "scope",
    )


def test_oauth_relevance():

    relevant = calculate_oauth_relevance(
        "OAuth authorization code access token "
        "client secret redirect URI PKCE"
    )

    irrelevant = calculate_oauth_relevance(
        "Welcome to our company website"
    )

    assert relevant > irrelevant


def test_query_relevance():

    score = calculate_query_relevance(
        "Configure OAuth redirect URI",
        "OAuth redirect URI",
    )

    assert score == 1.0


def test_permissions_category():

    relevant = calculate_category_relevance(
        "OAuth scopes permissions bot scopes "
        "user scopes required permissions",
        "permissions",
    )

    irrelevant = calculate_category_relevance(
        "Welcome to the company homepage",
        "permissions",
    )

    assert relevant > irrelevant


def test_approval_timeline_penalty():

    token_score = calculate_category_relevance(
        "Access token expires within 7 days "
        "during token rotation",
        "approval_timeline",
    )

    approval_score = calculate_category_relevance(
        "The app review process takes 7 business days "
        "after the verification process",
        "approval_timeline",
    )

    assert approval_score > token_score


def test_boilerplate_detection():

    content = (
        "privacy policy cookie policy "
        "all rights reserved back to top"
    )

    assert is_boilerplate_chunk(content)


def test_boilerplate_ratio_bounds():

    ratio = calculate_boilerplate_ratio(
        "privacy policy OAuth documentation"
    )

    assert 0.0 <= ratio <= 1.0


def test_relevance_preserves_original_score():

    candidate = make_candidate(score=0.85)

    ranked = rank_candidate(
        candidate,
        "OAuth redirect URI",
    )

    assert ranked["score"] == 0.85

    assert ranked["similarity_score"] == 0.85

    assert 0 <= ranked["ranking_score"] <= 1


def test_content_is_not_modified():

    candidate = make_candidate()

    ranked = rank_candidate(
        candidate,
        "OAuth",
    )

    assert ranked["content"] == candidate["content"]


def test_duplicate_chunk_removed():

    candidate = make_candidate()

    results = deduplicate_candidates([
        candidate,
        dict(candidate),
    ])

    assert len(results) == 1


def test_duplicate_content_removed():

    results = deduplicate_candidates([
        make_candidate(identifier=1),
        make_candidate(identifier=2),
    ])

    assert len(results) == 1


def test_excluded_chunk_ids():

    candidate = make_candidate(identifier=1)

    results = deduplicate_candidates(
        [candidate],
        exclude_ids={"shared:1"},
    )

    assert results == []


def test_independent_sources_preserved():

    results = deduplicate_candidates([
        make_candidate(
            identifier=1,
            url="https://docs.slack.dev/oauth/",
        ),
        make_candidate(
            identifier=2,
            url="https://docs.slack.dev/scopes/",
        ),
    ])

    assert len(results) == 2


def test_source_diversity():

    candidates = [
        make_candidate(
            identifier=1,
            score=0.99,
        ),
        make_candidate(
            identifier=2,
            score=0.98,
        ),
        make_candidate(
            identifier=3,
            score=0.97,
        ),
        make_candidate(
            identifier=4,
            url="https://docs.slack.dev/scopes/",
            score=0.70,
        ),
    ]

    results = select_diverse_evidence(
        candidates,
        top_k=3,
        max_chunks_per_source=2,
    )

    assert len(results) == 3

    assert len({
        result["source_url"]
        for result in results
    }) == 2


def test_strict_source_limit():

    candidates = [
        make_candidate(identifier=1),
        make_candidate(identifier=2),
        make_candidate(identifier=3),
    ]

    results = select_diverse_evidence(
        candidates,
        top_k=3,
        max_chunks_per_source=1,
        allow_source_fallback=False,
    )

    assert len(results) == 1


def test_source_fallback():

    candidates = [
        make_candidate(identifier=1),
        make_candidate(identifier=2),
        make_candidate(identifier=3),
    ]

    results = select_diverse_evidence(
        candidates,
        top_k=3,
        max_chunks_per_source=1,
        allow_source_fallback=True,
    )

    assert len(results) == 3


def test_publication_safe_official():

    assert is_publication_safe(
        make_candidate()
    )


def test_publication_blocks_private():

    assert not is_publication_safe(
        make_candidate(official=False)
    )


def test_private_candidate_requires_session():

    assert not is_valid_candidate(
        make_candidate(official=False),
        provider="slack",
    )


def test_private_candidate_metadata():

    assert is_valid_candidate(
        make_candidate(official=False),
        provider="slack",
        session_id=SESSION,
    )


def test_wrong_provider_rejected():

    assert not is_valid_candidate(
        make_candidate(),
        provider="github",
    )


def test_legacy_evidence_rejected():

    candidate = make_candidate()

    candidate["trust_status"] = (
        "legacy_unverified"
    )

    assert not is_valid_candidate(
        candidate,
        provider="slack",
    )


def test_category_query_contains_provider():

    query = get_category_query(
        "permissions",
        "slack",
    )

    assert "slack" in query.lower()

    assert "scope" in query.lower()


def test_private_only_requires_session():

    with pytest.raises(
        RetrievalAuthorizationError
    ):

        retrieve_documents(
            "slack",
            "OAuth",
            include_shared=False,
        )


@patch("app.rag.retriever.embed_query")
@patch("app.rag.retriever.similarity_search")
@patch("app.rag.retriever.revalidate_results")
def test_existing_retrieval_interface(
    revalidate,
    search,
    embed,
):

    embed.return_value = np.ones(384)

    search.return_value = [
        make_candidate()
    ]

    revalidate.side_effect = fake_revalidation

    results = retrieve_documents(
        "slack",
        "OAuth",
        top_k=6,
    )

    assert len(results) == 1

    assert "ranking_score" in results[0]

    assert search.call_args.kwargs[
        "session_id"
    ] is None


@patch("app.rag.retriever.embed_query")
@patch("app.rag.retriever.similarity_search")
@patch("app.rag.retriever.revalidate_results")
def test_session_context_forwarded(
    revalidate,
    search,
    embed,
):

    embed.return_value = np.ones(384)

    search.return_value = [
        make_candidate(official=False)
    ]

    revalidate.side_effect = fake_revalidation

    results = retrieve_documents(
        "slack",
        "OAuth",
        session_id=SESSION,
    )

    assert len(results) == 1

    assert search.call_args.kwargs[
        "session_id"
    ] == SESSION

    assert results[0]["storage_scope"] == "session"


@patch("app.rag.retriever.embed_query")
@patch("app.rag.retriever.similarity_search")
@patch("app.rag.retriever.revalidate_results")
def test_publication_safe_vector_scope(
    revalidate,
    search,
    embed,
):

    embed.return_value = np.ones(384)

    search.return_value = [
        make_candidate(),
        make_candidate(
            identifier=2,
            official=False,
        ),
    ]

    revalidate.side_effect = fake_revalidation

    results = retrieve_publication_evidence(
        "slack",
        "OAuth",
    )

    assert len(results) == 1

    assert results[0]["official"] is True

    assert search.call_args.kwargs[
        "include_session"
    ] is False


@patch("app.rag.retriever.embed_query")
@patch("app.rag.retriever.similarity_search")
def test_unknown_provider(
    search,
    embed,
):

    embed.return_value = np.ones(384)

    search.return_value = []

    results = retrieve_documents(
        "fictionalapp123",
        "OAuth setup",
    )

    assert results == []


@patch("app.rag.retriever.embed_query")
@patch("app.rag.retriever.similarity_search")
@patch("app.rag.retriever.revalidate_results")
def test_revoked_candidate_removed(
    revalidate,
    search,
    embed,
):

    embed.return_value = np.ones(384)

    search.return_value = [
        make_candidate(official=False)
    ]

    revalidate.return_value = []

    results = retrieve_documents(
        "slack",
        "OAuth",
        session_id=SESSION,
    )

    assert results == []


@patch("app.rag.retriever.embed_query")
@patch("app.rag.retriever.similarity_search")
@patch("app.rag.retriever.revalidate_results")
def test_threshold_forwarded(
    revalidate,
    search,
    embed,
):

    embed.return_value = np.ones(384)

    search.return_value = []

    retrieve_documents(
        "slack",
        "OAuth",
        min_similarity=0.5,
    )

    assert search.call_args.kwargs[
        "min_score"
    ] == 0.5


@patch("app.rag.retriever.retrieve_documents")
def test_category_forwarded(retrieve):

    retrieve.return_value = []

    retrieve_category(
        "slack",
        "permissions",
        session_id=SESSION,
    )

    assert retrieve.call_args.kwargs[
        "category"
    ] == "permissions"

    assert retrieve.call_args.kwargs[
        "session_id"
    ] == SESSION


@patch("app.rag.retriever.revalidate_results")
def test_source_id_assignment(revalidate):

    revalidate.side_effect = fake_revalidation

    candidates = [
        make_candidate(
            identifier=1,
            url="https://docs.slack.dev/oauth/",
        ),
        make_candidate(
            identifier=2,
            url="https://docs.slack.dev/scopes/",
        ),
    ]

    evidence = prepare_research_evidence(
        candidates,
        provider="slack",
    )

    assert len(evidence) == 2

    assert {
        item["source_id"]
        for item in evidence
    } == {"S1", "S2"}


@patch("app.rag.retriever.embed_query")
@patch("app.rag.retriever.similarity_search")
@patch("app.rag.retriever.revalidate_results")
def test_diagnostics_counts(
    revalidate,
    search,
    embed,
):

    embed.return_value = np.ones(384)

    search.return_value = [
        make_candidate()
    ]

    revalidate.side_effect = fake_revalidation

    result = retrieve_with_diagnostics(
        "slack",
        "OAuth",
    )

    diagnostics = result["diagnostics"]

    assert diagnostics["vector_candidates"] == 1

    assert diagnostics["returned_chunks"] == 1

    assert diagnostics["shared_results"] == 1

    assert diagnostics["session_results"] == 0
