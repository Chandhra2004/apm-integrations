
from unittest.mock import patch

from app.rag.discovery import (
    discover_sources,
    discover_cached_sources,
    build_search_queries,
    is_official_url,
    build_candidate,
    deduplicate_candidates,
)

from app.rag.domain_registry import (
    create_session_id,
    confirm_source,
    revoke_source,
)


def test_registered_provider():

    result = discover_cached_sources(
        "slack"
    )

    assert result["official_sources"]

    assert all(

        source["official"]

        for source in result["official_sources"]
    )


def test_unknown_provider():

    result = discover_cached_sources(
        "fictionalappzxq987"
    )

    assert result["status"] == "no_sources"

    assert not result["official_sources"]


def test_provider_aliases():

    result = discover_cached_sources(
        "Google-Drive"
    )

    assert result["provider"] == "google drive"

    assert result["official_sources"]


def test_provider_specific_queries():

    queries = build_search_queries(
        "telegram"
    )

    combined = " ".join(
        queries
    ).lower()

    assert "botfather" in combined

    assert "bot token" in combined


def test_fake_official_domain():

    assert not is_official_url(

        "slack",

        "https://docs.slack.dev.example.com/oauth",
    )


def test_private_ip_blocked():

    candidate = build_candidate(

        "testapp",

        "https://127.0.0.1/admin",
    )

    assert candidate["trust_status"] == "blocked"

    assert not candidate["eligible_for_research"]


def test_shared_platform_policy():

    assert not is_official_url(

        "whatsapp",

        "https://www.postman.com/random-user/docs/",
    )

    assert is_official_url(

        "whatsapp",

        "https://www.postman.com/meta/"
        "whatsapp-business-platform/overview",
    )


def test_candidate_deduplication():

    first = build_candidate(

        "testapp",

        "https://example.com/docs/oauth#setup",

        title="Testapp OAuth documentation",
    )

    second = build_candidate(

        "testapp",

        "https://example.com/docs/oauth",

        title="Testapp OAuth documentation",
    )

    result = deduplicate_candidates(

        "testapp",

        [first, second],
    )

    assert len(result) == 1


def test_search_failure_fallback():

    with patch(

        "app.rag.discovery.search_documentation",

        side_effect=RuntimeError(
            "Synthetic search failure"
        ),
    ):

        result = discover_sources(
            "slack"
        )

    assert result["official_sources"]

    assert result["fallback_used"]

    assert result["status"] == "partial"

    assert result["errors"]


def test_unknown_provider_confirmation():

    fake_results = [

        {

            "url": "https://example.com/docs/oauth",

            "title": "Testapp OAuth API documentation",

            "snippet": (
                "OAuth authentication and "
                "application permissions"
            ),
        }
    ]

    with patch(

        "app.rag.discovery.search_documentation",

        return_value=fake_results,
    ):

        result = discover_sources(
            "testapp"
        )

    assert result["status"] == (
        "source_confirmation_required"
    )

    assert not result["official_sources"]

    assert result["unconfirmed_candidates"]

    assert result["source_confirmation_required"]


def test_session_confirmed_source_isolation():

    provider = "phase5b discovery test"

    url = "https://example.com/docs/oauth"

    session_a = create_session_id()

    session_b = create_session_id()

    try:

        with patch(

            "app.rag.domain_registry."
            "validate_public_hostname",

            return_value=["93.184.216.34"],
        ):

            confirm_source(

                provider,

                url,

                session_a,
            )

        result_a = discover_cached_sources(

            provider,

            session_id=session_a,
        )

        result_b = discover_cached_sources(

            provider,

            session_id=session_b,
        )

        global_result = discover_cached_sources(
            provider
        )

        assert len(

            result_a["confirmed_sources"]

        ) == 1

        assert not result_a["official_sources"]

        assert not result_b["confirmed_sources"]

        assert not global_result["confirmed_sources"]

        assert not result_a[
            "source_confirmation_required"
        ]

    finally:

        revoke_source(

            provider,

            url,

            session_a,
        )


def test_revoked_source_not_discovered():

    provider = "phase5b revocation test"

    url = "https://example.com/docs/oauth"

    session = create_session_id()

    try:

        with patch(

            "app.rag.domain_registry."
            "validate_public_hostname",

            return_value=["93.184.216.34"],
        ):

            confirm_source(

                provider,

                url,

                session,
            )

        revoke_source(

            provider,

            url,

            session,
        )

        result = discover_cached_sources(

            provider,

            session_id=session,
        )

        assert not result["confirmed_sources"]

    finally:

        revoke_source(

            provider,

            url,

            session,
        )


def test_ranking_does_not_change_trust():

    candidate = build_candidate(

        "testapp",

        "https://example.com/docs/oauth",

        title=(
            "Testapp official developer OAuth "
            "API authentication documentation"
        ),

        snippet=(
            "App registration access tokens "
            "permissions scopes redirect URI "
            "administrator approval"
        ),
    )

    assert candidate["score"] > 15

    assert candidate["trust_status"] == "unconfirmed"

    assert candidate["official"] is False

    assert candidate["eligible_for_research"] is False
