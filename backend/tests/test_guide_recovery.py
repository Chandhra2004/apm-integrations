import pytest

from app.agents.evidence import (
    normalize_text,
    resolve_reference,
    validate_claim_evidence,
    repair_claim_evidence,
    make_source_map,
)

from app.agents.verification_agent import (
    verify_claims,
)

from app.guides.recovery import (
    get_missing_categories,
    merge_recovery_report,
    recover_missing_categories,
)

from app.guides.builder import (
    check_publication_eligibility,
)

from app.quality.assessment import (
    assess_integration,
)

from app.quality.schemas import (
    IntegrationAssessment,
)


URL = (
    "https://docs.slack.dev/"
    "authentication/installing-with-oauth/"
)


def make_source(
    source_id,
    content,
    url=URL,
):

    return {
        "source_id": source_id,
        "source_url": url,
        "title": "Synthetic test fixture",
        "content": content,
    }


def make_claim(
    category,
    statement,
    source_id,
    quote,
):

    return {
        "category": category,
        "statement": statement,
        "status": "SUPPORTED",
        "reason": "Synthetic test fixture.",
        "evidence": [{
            "source_id": source_id,
            "quote": quote,
        }],
    }


def make_report(
    claims=None,
    sources=None,
):

    return {
        "provider": "slack",
        "status": "partial",
        "claims": claims or [],
        "sources": sources or [],
        "verification_summary": {},
        "workflow_trace": [],
        "errors": [],
        "unanswered_questions": [],
    }


def test_whitespace_normalization():

    assert normalize_text(
        "OAuth\u00a0requires\n  consent ."
    ) == "OAuth requires consent."


def test_unicode_quote_normalization():

    assert normalize_text(
        "Use the “scope” parameter."
    ) == 'Use the "scope" parameter.'


def test_endpoint_case_preserved():

    assert normalize_text(
        "https://example.com/OAuth"
    ) != normalize_text(
        "https://example.com/oauth"
    )


def test_unique_source_id_repair():

    quote = "The application requests permission scopes."

    sources = {
        "S7": make_source(
            "S7",
            "Unrelated application configuration.",
        ),
        "S8": make_source(
            "S8",
            quote,
        ),
    }

    result, reason = resolve_reference(
        {
            "source_id": "S7",
            "quote": quote,
        },
        sources,
    )

    assert result["source_id"] == "S8"

    assert "repaired" in reason


def test_ambiguous_source_repair_rejected():

    quote = "The application requests permission scopes."

    sources = {
        "S8": make_source("S8", quote),
        "S9": make_source("S9", quote),
    }

    result, _ = resolve_reference(
        {
            "source_id": "S7",
            "quote": quote,
        },
        sources,
    )

    assert result is None


def test_fabricated_quote_rejected():

    sources = {
        "S1": make_source(
            "S1",
            "The application requests permission scopes.",
        )
    }

    result, _ = resolve_reference(
        {
            "source_id": "S1",
            "quote": (
                "All applications require "
                "a 90-day provider review."
            ),
        },
        sources,
    )

    assert result is None


def test_duplicate_source_ids_rejected():

    with pytest.raises(ValueError):

        make_source_map([
            make_source(
                "S1",
                "First documentation source.",
            ),
            make_source(
                "S1",
                "Second documentation source.",
            ),
        ])


def test_invalid_reference_not_silently_removed():

    quote = "The application requests permission scopes."

    claim = make_claim(
        "permissions",
        quote,
        "S1",
        quote,
    )

    claim["evidence"].append({
        "source_id": "S9",
        "quote": (
            "This quotation does not exist."
        ),
    })

    corrected, valid, _ = (
        repair_claim_evidence(
            claim,
            {
                "S1": make_source(
                    "S1",
                    quote,
                )
            },
        )
    )

    assert not valid

    assert len(
        corrected["evidence"]
    ) == 2


def test_semantic_verification_required(
    monkeypatch,
):

    quote = "Applications can request read permissions."

    claim = make_claim(
        "permissions",
        "Applications can request write permissions.",
        "S1",
        quote,
    )

    def mock_ask_json(**kwargs):

        return {
            "decisions": [{
                "status": "UNVERIFIED",
                "reason": (
                    "Evidence establishes read "
                    "permissions, not write permissions."
                ),
            }]
        }

    monkeypatch.setattr(
        "app.agents.verification_agent.ask_json",
        mock_ask_json,
    )

    result = verify_claims(
        [claim],
        [make_source("S1", quote)],
    )

    assert result[0]["status"] == "UNVERIFIED"


def test_failed_verification_not_supported(
    monkeypatch,
):

    quote = "Applications can request read permissions."

    claim = make_claim(
        "permissions",
        quote,
        "S1",
        quote,
    )

    def fail(**kwargs):

        raise RuntimeError(
            "Simulated inference failure"
        )

    monkeypatch.setattr(
        "app.agents.verification_agent.ask_json",
        fail,
    )

    result = verify_claims(
        [claim],
        [make_source("S1", quote)],
    )

    assert result[0]["status"] == "UNVERIFIED"


def test_missing_permissions_detected():

    registration = (
        "Register an application in the developer console."
    )

    oauth = (
        "Exchange the authorization code for an access token."
    )

    report = make_report(
        claims=[
            make_claim(
                "app_registration",
                registration,
                "S1",
                registration,
            ),
            make_claim(
                "oauth_flow",
                oauth,
                "S2",
                oauth,
            ),
        ],
        sources=[
            make_source("S1", registration),
            make_source("S2", oauth),
        ],
    )

    assert get_missing_categories(
        report
    ) == ["permissions"]


def test_recovery_source_id_remapping():

    registration = (
        "Register an application in the developer console."
    )

    permissions = (
        "Applications request permissions using scopes."
    )

    original = make_report(
        claims=[
            make_claim(
                "app_registration",
                registration,
                "S1",
                registration,
            )
        ],
        sources=[
            make_source("S1", registration)
        ],
    )

    recovered = make_report(
        claims=[
            make_claim(
                "permissions",
                permissions,
                "S1",
                permissions,
            )
        ],
        sources=[
            make_source("S1", permissions)
        ],
    )

    merged, added = merge_recovery_report(
        original,
        recovered,
        "permissions",
    )

    assert added == 1

    assert len(merged["sources"]) == 2

    new_claim = merged["claims"][-1]

    assert new_claim["evidence"][0][
        "source_id"
    ] == "S2"

    valid, _ = validate_claim_evidence(
        new_claim,
        make_source_map(
            merged["sources"]
        ),
    )

    assert valid


def test_recovery_attempts_bounded(
    monkeypatch,
):

    calls = []

    def mock_research(
        provider,
        category,
        attempt,
    ):

        calls.append(
            (category, attempt)
        )

        return make_report()

    monkeypatch.setattr(
        "app.guides.recovery.run_category_research",
        mock_research,
    )

    _, recovery = recover_missing_categories(
        report=make_report(),
        provider="slack",
        max_attempts_per_category=2,
        max_total_attempts=2,
    )

    assert len(calls) == 2

    assert recovery["total_attempts"] == 2

    assert not recovery["recovery_successful"]


def test_unverified_recovery_not_merged():

    quote = (
        "Applications request permissions using scopes."
    )

    claim = make_claim(
        "permissions",
        quote,
        "S1",
        quote,
    )

    claim["status"] = "UNVERIFIED"

    recovered = make_report(
        claims=[claim],
        sources=[
            make_source("S1", quote)
        ],
    )

    merged, added = merge_recovery_report(
        make_report(),
        recovered,
        "permissions",
    )

    assert added == 0

    assert merged["claims"] == []


def test_invalid_evidence_cannot_publish():

    report = make_report(
        claims=[
            make_claim(
                "permissions",
                "Unsupported statement.",
                "S1",
                "Fabricated documentation quotation.",
            )
        ],
        sources=[
            make_source(
                "S1",
                "Actual documentation content.",
            )
        ],
    )

    eligibility = (
        check_publication_eligibility(report)
    )

    assert not eligibility["eligible"]

    assert eligibility["supported_claims"] == 0


def test_complete_assessment_has_approval():

    result = assess_integration(
        make_report()
    )

    validated = (
        IntegrationAssessment.model_validate(
            result
        )
    )

    assert validated.approval is not None