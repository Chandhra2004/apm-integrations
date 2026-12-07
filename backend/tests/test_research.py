
from app.agents.verification_agent import (
    validate_claim_evidence,
    verify_claims
)

from app.rag.discovery import is_official_url

from app.llm import parse_json_response


EVIDENCE = {
    "S1": {
        "source_id": "S1",
        "content": (
            "Slack supports the oauth.v2.access method "
            "for exchanging authorization codes."
        )
    }
}


def test_valid_citation():

    claim = {
        "statement": "Slack uses oauth.v2.access.",
        "evidence": [
            {
                "source_id": "S1",
                "quote": "Slack supports the oauth.v2.access method"
            }
        ]
    }

    valid, reason = validate_claim_evidence(
        claim,
        EVIDENCE
    )

    assert valid is True


def test_fake_citation():

    claim = {
        "statement": "Invented claim",
        "evidence": [
            {
                "source_id": "S999",
                "quote": "This is an invented quote."
            }
        ]
    }

    valid, reason = validate_claim_evidence(
        claim,
        EVIDENCE
    )

    assert valid is False


def test_fabricated_quote():

    claim = {
        "statement": "Approval takes 24 hours.",
        "evidence": [
            {
                "source_id": "S1",
                "quote": "Approval is guaranteed within 24 hours."
            }
        ]
    }

    valid, reason = validate_claim_evidence(
        claim,
        EVIDENCE
    )

    assert valid is False


def test_missing_evidence():

    claim = {
        "statement": "Unsupported claim",
        "evidence": []
    }

    valid, reason = validate_claim_evidence(
        claim,
        EVIDENCE
    )

    assert valid is False


def test_official_domain():

    assert is_official_url(
        "slack",
        "https://docs.slack.dev/authentication/"
    )


def test_fake_domain():

    assert not is_official_url(
        "slack",
        "https://docs.slack.dev.fake-site.com/oauth"
    )


def test_unknown_provider():

    assert not is_official_url(
        "imaginaryapp",
        "https://imaginaryapp.com/oauth"
    )


def test_json_parser():

    result = parse_json_response(
        '```json\n{"provider":"slack"}\n```'
    )

    assert result["provider"] == "slack"


def test_unrelated_real_quote(monkeypatch):

    claim = {
        "category": "approval_timeline",
        "statement": "Slack guarantees approval in 24 hours.",
        "evidence": [
            {
                "source_id": "S1",
                "quote": "Slack supports the oauth.v2.access method"
            }
        ]
    }

    def mock_verifier(**kwargs):
        return {
            "decisions": [
                {
                    "status": "UNVERIFIED",
                    "reason": "Evidence is unrelated to approval."
                }
            ]
        }

    monkeypatch.setattr(
        "app.agents.verification_agent.ask_json",
        mock_verifier
    )

    result = verify_claims(
        [claim],
        list(EVIDENCE.values())
    )

    assert result[0]["status"] == "UNVERIFIED"


from app.agents.research_mode import is_full_guide
from app.agents.verification_agent import normalize_text


def test_focused_research_mode():
    assert not is_full_guide(
        "What is the Slack OAuth authorization endpoint?"
    )


def test_full_guide_research_mode():
    assert is_full_guide(
        "Generate a complete OAuth integration guide for Slack"
    )


def test_quote_punctuation_normalization():
    assert normalize_text(
        "Configure your app settings ."
    ) == normalize_text(
        "Configure your app settings."
    )


def test_quote_whitespace_normalization():
    assert normalize_text(
        "OAuth   authorization\nendpoint"
    ) == "OAuth authorization endpoint"


def test_zero_width_character_normalization():
    assert normalize_text(
        "OAuth \u200b authorization"
    ) == "OAuth authorization"


def test_different_endpoints_remain_different():
    assert normalize_text(
        "https://slack.com/oauth/v2/authorize"
    ) != normalize_text(
        "https://slack.com/oauth/fake/authorize"
    )


from app.agents.research_mode import is_full_guide
from app.agents.verification_agent import normalize_text


def test_focused_research_mode():
    assert not is_full_guide(
        "What is the Slack OAuth authorization endpoint?"
    )


def test_full_guide_research_mode():
    assert is_full_guide(
        "Generate a complete OAuth integration guide for Slack"
    )


def test_quote_punctuation_normalization():
    assert normalize_text(
        "Configure your app settings ."
    ) == normalize_text(
        "Configure your app settings."
    )


def test_quote_whitespace_normalization():
    assert normalize_text(
        "OAuth   authorization\nendpoint"
    ) == "OAuth authorization endpoint"


def test_zero_width_character_normalization():
    assert normalize_text(
        "OAuth \u200b authorization"
    ) == "OAuth authorization"


def test_different_endpoints_remain_different():
    assert normalize_text(
        "https://slack.com/oauth/v2/authorize"
    ) != normalize_text(
        "https://slack.com/oauth/fake/authorize"
    )
