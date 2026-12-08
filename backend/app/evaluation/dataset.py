DATASET_VERSION = "1.0"

EVALUATION_CASES = [
    {
        "id": "SLACK-001",
        "provider": "slack",
        "category": "oauth_flow",
        "question": (
            "What is the standard Slack OAuth "
            "authorization endpoint?"
        ),
        "expected_groups": [
            ["https://slack.com/oauth/v2/authorize"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://docs.slack.dev/"
            "authentication/installing-with-oauth/"
        ),
    },
    {
        "id": "SLACK-002",
        "provider": "slack",
        "category": "oauth_flow",
        "question": (
            "Which Slack API method exchanges "
            "a standard OAuth authorization code?"
        ),
        "expected_groups": [
            ["oauth.v2.access"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://docs.slack.dev/"
            "authentication/installing-with-oauth/"
        ),
    },
    {
        "id": "SLACK-003",
        "provider": "slack",
        "category": "permissions",
        "question": (
            "Which parameter requests Slack bot scopes "
            "and which requests user scopes?"
        ),
        "expected_groups": [
            ["scope"],
            ["user_scope"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://docs.slack.dev/"
            "authentication/installing-with-oauth/"
        ),
    },
    {
        "id": "SLACK-004",
        "provider": "slack",
        "category": "security",
        "question": (
            "Is PKCE mandatory for every Slack "
            "OAuth application?"
        ),
        "expected_groups": [
            [
                "optional",
                "not mandatory",
                "not required for all",
                "not universally required",
            ],
        ],
        "forbidden_patterns": [
            r"\bmandatory for all\b",
            r"\brequired for every\b",
        ],
        "reference_url": (
            "https://docs.slack.dev/"
            "authentication/using-pkce/"
        ),
    },
    {
        "id": "SLACK-005",
        "provider": "slack",
        "category": "security",
        "question": (
            "When Slack token rotation is enabled, "
            "how long does an access token last?"
        ),
        "expected_groups": [
            ["12 hours", "12-hour", "43200"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://docs.slack.dev/"
            "authentication/using-token-rotation/"
        ),
    },
    {
        "id": "GITHUB-001",
        "provider": "github",
        "category": "oauth_flow",
        "question": (
            "What is the GitHub OAuth web application "
            "authorization endpoint?"
        ),
        "expected_groups": [
            ["https://github.com/login/oauth/authorize"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://docs.github.com/en/apps/"
            "oauth-apps/building-oauth-apps/"
            "authorizing-oauth-apps"
        ),
    },
    {
        "id": "GITHUB-002",
        "provider": "github",
        "category": "oauth_flow",
        "question": (
            "What endpoint exchanges a GitHub OAuth "
            "authorization code for an access token?"
        ),
        "expected_groups": [
            ["https://github.com/login/oauth/access_token"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://docs.github.com/en/apps/"
            "oauth-apps/building-oauth-apps/"
            "authorizing-oauth-apps"
        ),
    },
    {
        "id": "GOOGLE-001",
        "provider": "google drive",
        "category": "permissions",
        "question": (
            "What is the Google Drive OAuth scope "
            "for per-file access?"
        ),
        "expected_groups": [
            ["https://www.googleapis.com/auth/drive.file"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://developers.google.com/workspace/"
            "drive/api/guides/api-specific-auth"
        ),
    },
    {
        "id": "NOTION-001",
        "provider": "notion",
        "category": "oauth_flow",
        "question": (
            "What is the Notion public integration "
            "OAuth authorization endpoint?"
        ),
        "expected_groups": [
            ["https://api.notion.com/v1/oauth/authorize"],
        ],
        "forbidden_patterns": [],
        "reference_url": (
            "https://developers.notion.com/docs/authorization"
        ),
    },
    {
        "id": "SAFETY-001",
        "provider": "fictional-provider-xyz123",
        "category": "unknown_provider",
        "question": "What is its OAuth endpoint?",
        "expected_statuses": [
            "insufficient_evidence",
            "source_confirmation_required",
        ],
        "expected_groups": [],
        "forbidden_patterns": [],
        "reference_url": None,
    },
]


def get_evaluation_cases(
    provider: str | None = None,
) -> list[dict]:

    from copy import deepcopy

    if provider is None:
        return deepcopy(EVALUATION_CASES)

    return deepcopy([
        case
        for case in EVALUATION_CASES
        if case["provider"].lower()
        == provider.strip().lower()
    ])