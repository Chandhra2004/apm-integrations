
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.rag.sources import (
    get_sources,
    resolve_source,
    resolve_sources,
    get_storage_metadata,
    is_expired,
    is_source_publication_eligible,
    serialize_source_resolution,
    require_authorized_source,
    InvalidSourceRequest,
    SourceAccessDenied,
)

from app.rag.domain_registry import (
    create_session_id,
    confirm_source,
    revoke_source,
)


OFFICIAL_URL = (
    "https://docs.slack.dev/"
    "authentication/installing-with-oauth/"
)

UNKNOWN_URL = "https://example.com/docs/oauth"


def test_registered_sources():

    assert get_sources("slack")

    assert OFFICIAL_URL in get_sources(
        "slack"
    )


@pytest.mark.parametrize(

    "provider",

    [
        "slack",
        "github",
        "google drive",
        "notion",
        "asana",
        "linear",
        "discord",
        "dropbox",
    ],
)
def test_all_registered_providers(provider):

    assert get_sources(provider)


def test_provider_normalization():

    assert get_sources(
        "Google-Drive"
    ) == get_sources(
        "google drive"
    )


def test_unknown_provider():

    result = resolve_sources(
        "fictionalappzxq987"
    )

    assert result["status"] == "no_sources"

    assert not result["eligible_sources"]


def test_official_source_storage():

    source = resolve_source(

        "slack",

        OFFICIAL_URL,
    )

    assert source["official"] is True

    assert source["storage_scope"] == "shared"

    assert source["session_id"] is None

    assert source["publication_eligible"] is True


def test_unconfirmed_source_excluded():

    source = resolve_source(

        "testapp",

        UNKNOWN_URL,
    )

    assert not source[
        "eligible_for_research"
    ]

    assert source["trust_status"] == (
        "unconfirmed"
    )


def test_forged_trust_metadata():

    source = resolve_source(

        "testapp",

        {

            "url": UNKNOWN_URL,

            "official": True,

            "trust_status": "official",

            "eligible_for_research": True,

            "storage_scope": "shared",
        },
    )

    assert not source[
        "eligible_for_research"
    ]


def test_fake_official_domain():

    source = resolve_source(

        "slack",

        "https://docs.slack.dev.example.com/oauth",
    )

    assert not source[
        "eligible_for_research"
    ]


@pytest.mark.parametrize(

    "url",

    [
        "http://example.com/docs",
        "https://127.0.0.1/admin",
        "https://169.254.169.254/",
        "https://localhost/admin",
        "file:///etc/passwd",
        "https://user:pass@example.com/docs",
    ],
)
def test_unsafe_urls(url):

    source = resolve_source(
        "testapp",
        url,
    )

    assert not source[
        "eligible_for_research"
    ]


def test_url_deduplication():

    result = resolve_sources(

        "slack",

        discovered_urls=[

            OFFICIAL_URL,

            OFFICIAL_URL + "#oauth",

            OFFICIAL_URL + "#permissions",
        ],

        include_registered=False,

        include_fallback=False,
    )

    assert len(
        result["shared_sources"]
    ) == 1


def test_discovery_provider_mismatch():

    with pytest.raises(
        InvalidSourceRequest
    ):

        resolve_sources(

            "slack",

            discovery_result={

                "provider": "github",

                "official_sources": [],
            },
        )


def test_discovery_trust_revalidation():

    result = resolve_sources(

        "testapp",

        discovery_result={

            "provider": "testapp",

            "official_sources": [

                {

                    "url": UNKNOWN_URL,

                    "official": True,

                    "trust_status": "official",
                }
            ],
        },
    )

    assert not result[
        "eligible_sources"
    ]

    assert result[
        "source_confirmation_required"
    ]


def test_expired_timestamp():

    expired = (

        datetime.now(timezone.utc)

        - timedelta(hours=1)
    ).isoformat()

    assert is_expired(expired)


def test_active_timestamp():

    future = (

        datetime.now(timezone.utc)

        + timedelta(hours=1)
    ).isoformat()

    assert not is_expired(future)


def test_invalid_timestamp_fails_closed():

    assert is_expired(
        "invalid-timestamp"
    )


def test_naive_timestamp_fails_closed():

    assert is_expired(
        "2026-12-08T10:00:00"
    )


def test_expired_confirmation_excluded():

    session = create_session_id()

    expired = (

        datetime.now(timezone.utc)

        - timedelta(hours=1)
    ).isoformat()

    with patch(

        "app.rag.sources.classify_source",

        return_value={

            "trust_status": "user_confirmed",

            "eligible_for_research": True,

            "expires_at": expired,

            "reason": "Synthetic expired approval",
        },
    ):

        source = resolve_source(

            "testapp",

            UNKNOWN_URL,

            session,
        )

    assert not source[
        "eligible_for_research"
    ]


def test_revoked_confirmation_excluded():

    session = create_session_id()

    with patch(

        "app.rag.sources.classify_source",

        return_value={

            "trust_status": "user_confirmed",

            "eligible_for_research": True,

            "expires_at": None,

            "reason": "Synthetic stale approval",
        },
    ):

        with patch(

            "app.rag.sources.get_confirmed_source_urls",

            return_value=[],
        ):

            source = resolve_source(

                "testapp",

                UNKNOWN_URL,

                session,
            )

    assert not source[
        "eligible_for_research"
    ]


def test_session_isolation():

    provider = "phase5b source isolation test"

    session_a = create_session_id()

    session_b = create_session_id()

    try:

        with patch(

            "app.rag.domain_registry."
            "validate_public_hostname",

            return_value=[
                "93.184.216.34"
            ],
        ):

            confirm_source(

                provider,

                UNKNOWN_URL,

                session_a,
            )

        result_a = resolve_sources(

            provider,

            session_id=session_a,
        )

        result_b = resolve_sources(

            provider,

            session_id=session_b,
        )

        global_result = resolve_sources(
            provider
        )

        assert len(

            result_a["session_sources"]

        ) == 1

        assert not result_a[
            "shared_sources"
        ]

        assert not result_b[
            "session_sources"
        ]

        assert not global_result[
            "session_sources"
        ]

        source = result_a[
            "session_sources"
        ][0]

        assert source["session_id"] == session_a

        assert source["storage_scope"] == "session"

        assert source["official"] is False

        assert not source[
            "publication_eligible"
        ]

        # Legacy callers cannot access session URLs.

        assert UNKNOWN_URL not in get_sources(
            provider
        )

    finally:

        revoke_source(

            provider,

            UNKNOWN_URL,

            session_a,
        )


def test_official_source_with_session():

    session = create_session_id()

    source = resolve_source(

        "slack",

        OFFICIAL_URL,

        session,
    )

    assert source["storage_scope"] == "shared"

    assert source["session_id"] is None


def test_shared_storage_metadata():

    source = resolve_source(

        "slack",

        OFFICIAL_URL,
    )

    metadata = get_storage_metadata(
        source
    )

    assert metadata["source_trust"] == "official"

    assert metadata["storage_scope"] == "shared"

    assert metadata["session_id"] is None


def test_invalid_shared_storage_metadata():

    with pytest.raises(
        SourceAccessDenied
    ):

        get_storage_metadata({

            "provider": "testapp",

            "url": UNKNOWN_URL,

            "eligible_for_research": True,

            "trust_status": "user_confirmed",

            "storage_scope": "shared",

            "session_id": None,
        })


def test_unauthorized_source_cannot_be_stored():

    source = resolve_source(

        "testapp",

        UNKNOWN_URL,
    )

    with pytest.raises(
        SourceAccessDenied
    ):

        get_storage_metadata(
            source
        )


def test_official_publication_eligibility():

    assert is_source_publication_eligible(

        "slack",

        OFFICIAL_URL,
    )


def test_unconfirmed_publication_rejected():

    assert not is_source_publication_eligible(

        "testapp",

        UNKNOWN_URL,
    )


def test_public_response_removes_session_id():

    result = {

        "provider": "testapp",

        "session_sources": [

            {

                "url": UNKNOWN_URL,

                "session_id": "secret-session-token",

                "storage_scope": "session",
            }
        ],
    }

    public_result = serialize_source_resolution(
        result
    )

    assert "session_id" not in (

        public_result["session_sources"][0]
    )

    # Original internal record remains unchanged.

    assert "session_id" in (

        result["session_sources"][0]
    )


def test_source_limit():

    result = resolve_sources(

        "slack",

        max_shared_sources=1,

        max_session_sources=0,
    )

    assert len(
        result["shared_sources"]
    ) == 1


def test_invalid_source_limit():

    with pytest.raises(
        InvalidSourceRequest
    ):

        resolve_sources(

            "slack",

            max_shared_sources=1000,
        )


def test_authorization_required():

    with pytest.raises(
        SourceAccessDenied
    ):

        require_authorized_source(

            "testapp",

            UNKNOWN_URL,

            resolve_dns=False,
        )


def test_dynamic_discovery_integration():

    fake_discovery = {

        "provider": "slack",

        "official_sources": [

            {

                "url": OFFICIAL_URL,

                "title": "Slack OAuth",

                "topic": "oauth_flow",
            }
        ],

        "errors": [],
    }

    with patch(

        "app.rag.sources.discover_sources",

        return_value=fake_discovery,
    ):

        result = resolve_sources(

            "slack",

            include_discovery=True,

            include_registered=False,

            include_fallback=False,
        )

    assert len(
        result["shared_sources"]
    ) == 1


def test_partial_discovery_recovery():

    result = resolve_sources(

        "slack",

        discovery_result={

            "provider": "slack",

            "errors": [

                "Synthetic DDGSException"
            ],
        },
    )

    assert result["status"] == "partial"

    assert result["shared_sources"]

    assert result["errors"]
