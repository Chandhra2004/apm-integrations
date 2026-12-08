import json

import pytest

from app.guides.registry import (
    validate_registry,
    resolve_provider_slug,
    list_prebuilt_providers,
    is_registered_official_url,
)

from app.guides.repository import (
    get_guide_path,
    get_guide_metadata,
    atomic_write_json,
    save_guide,
    UnknownProviderError,
    InvalidGuideError,
    GuideStorageError,
)

from app.guides.builder import (
    check_publication_eligibility,
)

from app.evaluation.evaluator import (
    summarize_results,
    contains_expected,
)


def test_registry_valid():

    assert validate_registry() == []


def test_twelve_providers():

    assert len(list_prebuilt_providers()) == 12


@pytest.mark.parametrize(
    "alias,expected",
    [
        ("GDrive", "google-drive"),
        ("Slack API", "slack"),
        ("GITHUB_API", "github"),
        ("Linear.app", "linear"),
    ],
)
def test_provider_alias(alias, expected):

    assert resolve_provider_slug(alias) == expected


def test_unknown_provider():

    assert resolve_provider_slug(
        "unknown-provider"
    ) is None


def test_fake_official_domain():

    assert not is_registered_official_url(
        "slack",
        "https://docs.slack.dev.evil.com/",
    )


def test_path_traversal():

    with pytest.raises(UnknownProviderError):

        get_guide_path("../../.env")


def test_invalid_schema():

    with pytest.raises(InvalidGuideError):

        save_guide({})


def test_atomic_write(tmp_path):

    path = tmp_path / "guide.json"

    atomic_write_json(path, {"version": 1})

    assert json.loads(
        path.read_text(encoding="utf-8")
    ) == {"version": 1}


def test_atomic_failure_preserves_file(
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "guide.json"

    atomic_write_json(path, {"version": 1})

    def fail_replace(*args):
        raise OSError("Simulated failure")

    monkeypatch.setattr(
        "app.guides.repository.os.replace",
        fail_replace,
    )

    with pytest.raises(GuideStorageError):

        atomic_write_json(
            path,
            {"version": 2},
        )

    assert json.loads(
        path.read_text(encoding="utf-8")
    ) == {"version": 1}

    assert not list(
        tmp_path.glob("*.tmp")
    )


def test_missing_guide(
    tmp_path,
    monkeypatch,
):

    monkeypatch.setattr(
        "app.guides.repository.GUIDES_DIR",
        tmp_path,
    )

    metadata = get_guide_metadata("slack")

    assert metadata["guide_status"] == "missing"

    assert not metadata["guide_available"]


def test_corrupted_guide(
    tmp_path,
    monkeypatch,
):

    monkeypatch.setattr(
        "app.guides.repository.GUIDES_DIR",
        tmp_path,
    )

    (tmp_path / "slack.json").write_text(
        "{invalid json",
        encoding="utf-8",
    )

    metadata = get_guide_metadata("slack")

    assert metadata["guide_status"] == "invalid"


def test_failed_report_not_publishable():

    result = check_publication_eligibility({
        "status": "failed",
        "claims": [],
        "sources": [],
    })

    assert not result["eligible"]


def test_focused_report_not_publishable():

    result = check_publication_eligibility({
        "status": "completed",
        "claims": [
            {
                "category": "oauth_flow",
                "status": "SUPPORTED",
            }
        ],
        "sources": [{}],
    })

    assert not result["eligible"]


def test_minimum_publication_coverage():

    from app.guides.builder import (
        check_publication_eligibility,
    )

    categories = [
        "app_registration",
        "oauth_flow",
        "permissions",
    ]

    quotations = [
        "Register the application in the developer console.",
        "Exchange the authorization code for an access token.",
        "Applications request permissions using scopes.",
    ]

    sources = []

    claims = []

    for index, category in enumerate(
        categories,
        start=1,
    ):

        quote = quotations[index - 1]

        source_id = f"S{index}"

        sources.append({
            "source_id": source_id,
            "source_url": (
                "https://docs.slack.dev/"
                "authentication/installing-with-oauth/"
            ),
            "content": quote,
        })

        claims.append({
            "category": category,
            "statement": quote,
            "status": "SUPPORTED",
            "reason": "Synthetic unit test fixture.",
            "evidence": [{
                "source_id": source_id,
                "quote": quote,
            }],
        })

    result = check_publication_eligibility({
        "provider": "slack",
        "status": "partial",
        "claims": claims,
        "sources": sources,
    })

    assert result["eligible"]

def test_evaluation_summary():

    result = summarize_results([
        {"passed": True},
        {"passed": False},
    ])

    assert result["automated_pass_rate"] == 50.0


def test_exact_token_matching():

    assert contains_expected(
        "Use the scope parameter.",
        "scope",
    )

    assert not contains_expected(
        "Use the user_scope parameter.",
        "scope",
    )
