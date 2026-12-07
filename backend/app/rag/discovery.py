
from urllib.parse import urlparse
from ddgs import DDGS


# Trusted domain registry.
# Extend this independently of the guide library.
OFFICIAL_DOMAINS = {
    "slack": ["docs.slack.dev", "api.slack.com", "slack.com"],
    "github": ["docs.github.com"],
    "google drive": ["developers.google.com"],
    "notion": ["developers.notion.com"],
    "asana": ["developers.asana.com"],
    "linear": ["linear.app"],
    "discord": ["discord.com"],
    "jira": ["developer.atlassian.com"],
    "microsoft teams": ["learn.microsoft.com"],
    "trello": ["developer.atlassian.com"],
    "dropbox": ["developers.dropbox.com", "dropbox.com"],
    "spotify": ["developer.spotify.com"],
    "zoom": ["developers.zoom.us"],
    "hubspot": ["developers.hubspot.com"],
    "shopify": ["shopify.dev"],
    "salesforce": ["developer.salesforce.com"],
    "figma": ["developers.figma.com"],
    "airtable": ["airtable.com"],
}


def is_official_url(provider: str, url: str) -> bool:
    parsed = urlparse(url)

    if parsed.scheme != "https":
        return False

    if parsed.username or parsed.password:
        return False

    host = (parsed.hostname or "").lower()

    return host in OFFICIAL_DOMAINS.get(
        provider.strip().lower(), []
    )


def discover_sources(
    provider: str,
    max_sources: int = 5
) -> dict:

    provider = provider.strip().lower()

    queries = [
        f"{provider} official developer documentation OAuth 2.0",
        f"{provider} OAuth app registration scopes authorization",
        f"{provider} developer app review approval requirements"
    ]

    official = []
    candidates = []
    errors = []
    seen = set()

    for query in queries:
        try:
            results = DDGS().text(
                query,
                max_results=5
            )

            for result in results:
                url = result.get("href", "")

                if not url or url in seen:
                    continue

                seen.add(url)

                item = {
                    "title": result.get("title", ""),
                    "url": url,
                    "snippet": result.get("body", "")
                }

                if is_official_url(provider, url):
                    official.append(item)
                else:
                    candidates.append(item)

        except Exception as exc:
            errors.append(str(exc))

    return {
        "provider": provider,
        "official_sources": official[:max_sources],
        "unconfirmed_candidates": candidates[:8],
        "errors": errors
    }
