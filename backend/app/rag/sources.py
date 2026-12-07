
PROVIDER_SOURCES = {
    "slack": [
        "https://docs.slack.dev/authentication/installing-with-oauth/",
        "https://docs.slack.dev/authentication/using-pkce/",
        "https://docs.slack.dev/authentication/using-token-rotation/",
    ],
    "github": [
        "https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app",
        "https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps",
        "https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps",
    ],
    "google drive": [
        "https://developers.google.com/identity/protocols/oauth2",
        "https://developers.google.com/workspace/drive/api/guides/api-specific-auth",
    ],
    "notion": [
        "https://developers.notion.com/docs/authorization",
    ],
}


def get_sources(provider: str) -> list[str]:
    return PROVIDER_SOURCES.get(
        provider.strip().lower(), []
    )
