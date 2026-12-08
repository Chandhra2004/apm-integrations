
from copy import deepcopy
from urllib.parse import urlparse
import re


# ==========================================
# REGISTRY CONFIGURATION
# ==========================================

REGISTRY_VERSION = "1.0"

GUIDE_SCHEMA_VERSION = "1.0"

DEFAULT_RESEARCH_TOPICS = [
    "Application registration requirements",
    "OAuth authorization endpoint",
    "OAuth token exchange endpoint",
    "Redirect URI requirements",
    "OAuth scopes and permissions",
    "User consent requirements",
    "Workspace administrator approval",
    "Organization administrator approval",
    "Provider application verification",
    "Marketplace review requirements",
    "Documented approval timelines",
    "Token expiration and refresh",
    "Security requirements",
    "Agent automation capabilities",
    "Required human intervention",
]


# ==========================================
# PROVIDER REGISTRY
# ==========================================

PROVIDER_REGISTRY = {

    # ======================================
    # 1. SLACK
    # ======================================

    "slack": {

        "slug": "slack",

        "name": "Slack",

        "category": "Communication",

        "description": (
            "Workplace communication platform "
            "with APIs for messaging, channels, "
            "workspaces and application integrations."
        ),

        "aliases": [
            "slack",
            "slack api",
            "slack app",
            "slack apps",
            "slack oauth",
            "slack bot",
        ],

        "official_domains": [
            "docs.slack.dev",
            "api.slack.com",
            "slack.com",
        ],

        "documentation_url": (
            "https://docs.slack.dev/"
            "authentication/installing-with-oauth/"
        ),

        "sources": [
            {
                "title": "Installing with OAuth",
                "url": (
                    "https://docs.slack.dev/"
                    "authentication/installing-with-oauth/"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Using PKCE",
                "url": (
                    "https://docs.slack.dev/"
                    "authentication/using-pkce/"
                ),
                "topic": "security",
            },
            {
                "title": "Using token rotation",
                "url": (
                    "https://docs.slack.dev/"
                    "authentication/using-token-rotation/"
                ),
                "topic": "token_lifecycle",
            },
            {
                "title": "Slack API scopes",
                "url": (
                    "https://docs.slack.dev/reference/scopes/"
                ),
                "topic": "permissions",
            },
            {
                "title": "Slack application distribution",
                "url": (
                    "https://docs.slack.dev/distribution/"
                ),
                "topic": "approval",
            },
        ],

        "research_topics": [
            "Bot scopes versus user scopes",
            "Standard OAuth versus user-centric OAuth",
            "Workspace installation policies",
            "Slack Marketplace review versus app installation",
            "Optional token rotation",
            "PKCE applicability",
            "Authorized messaging and channel operations",
        ],

        "brand_color": "#611F69",

        "prebuilt": True,

        "priority": 1,
    },

    # ======================================
    # 2. GITHUB
    # ======================================

    "github": {

        "slug": "github",

        "name": "GitHub",

        "category": "Developer Tools",

        "description": (
            "Software development platform "
            "providing APIs for repositories, "
            "issues, pull requests and developer workflows."
        ),

        "aliases": [
            "github",
            "github api",
            "github oauth",
            "github oauth app",
            "github apps",
            "github app",
            "git hub",
        ],

        "official_domains": [
            "docs.github.com",
            "github.com",
        ],

        "documentation_url": (
            "https://docs.github.com/en/apps/oauth-apps"
        ),

        "sources": [
            {
                "title": "Creating an OAuth app",
                "url": (
                    "https://docs.github.com/en/apps/"
                    "oauth-apps/building-oauth-apps/"
                    "creating-an-oauth-app"
                ),
                "topic": "app_registration",
            },
            {
                "title": "Authorizing OAuth apps",
                "url": (
                    "https://docs.github.com/en/apps/"
                    "oauth-apps/building-oauth-apps/"
                    "authorizing-oauth-apps"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Scopes for OAuth apps",
                "url": (
                    "https://docs.github.com/en/apps/"
                    "oauth-apps/building-oauth-apps/"
                    "scopes-for-oauth-apps"
                ),
                "topic": "permissions",
            },
            {
                "title": "Differences between GitHub Apps and OAuth apps",
                "url": (
                    "https://docs.github.com/en/apps/"
                    "oauth-apps/building-oauth-apps/"
                    "differences-between-github-apps-and-oauth-apps"
                ),
                "topic": "integration_types",
            },
            {
                "title": "Organization OAuth app access restrictions",
                "url": (
                    "https://docs.github.com/en/organizations/"
                    "managing-oauth-access-to-your-organizations-data/"
                    "about-oauth-app-access-restrictions"
                ),
                "topic": "approval",
            },
        ],

        "research_topics": [
            "OAuth Apps versus GitHub Apps",
            "OAuth web application flow",
            "OAuth device flow",
            "Repository access scopes",
            "Organization OAuth app restrictions",
            "Organization owner approval",
            "Repository and issue automation",
        ],

        "brand_color": "#24292F",

        "prebuilt": True,

        "priority": 2,
    },

    # ======================================
    # 3. GOOGLE DRIVE
    # ======================================

    "google-drive": {

        "slug": "google-drive",

        "name": "Google Drive",

        "category": "Productivity",

        "description": (
            "Cloud file storage and collaboration "
            "service with APIs for files, folders, "
            "permissions and document management."
        ),

        "aliases": [
            "google drive",
            "google-drive",
            "gdrive",
            "g drive",
            "google drive api",
            "google drive oauth",
            "drive api",
        ],

        "official_domains": [
            "developers.google.com",
            "support.google.com",
            "cloud.google.com",
        ],

        "documentation_url": (
            "https://developers.google.com/"
            "workspace/drive/api/guides/api-specific-auth"
        ),

        "sources": [
            {
                "title": "Using OAuth 2.0 to access Google APIs",
                "url": (
                    "https://developers.google.com/"
                    "identity/protocols/oauth2"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "OAuth for web server applications",
                "url": (
                    "https://developers.google.com/"
                    "identity/protocols/oauth2/web-server"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Google Drive API authorization",
                "url": (
                    "https://developers.google.com/"
                    "workspace/drive/api/guides/api-specific-auth"
                ),
                "topic": "permissions",
            },
            {
                "title": "Configure OAuth consent",
                "url": (
                    "https://developers.google.com/"
                    "workspace/guides/configure-oauth-consent"
                ),
                "topic": "app_registration",
            },
            {
                "title": "OAuth application verification",
                "url": (
                    "https://support.google.com/"
                    "cloud/answer/9110914"
                ),
                "topic": "approval",
            },
            {
                "title": "Restricted scope verification",
                "url": (
                    "https://developers.google.com/"
                    "identity/protocols/oauth2/production-readiness/"
                    "restricted-scope-verification"
                ),
                "topic": "approval",
            },
        ],

        "research_topics": [
            "Google Cloud project and OAuth client setup",
            "OAuth consent screen configuration",
            "Internal versus external applications",
            "Testing versus production publishing",
            "Sensitive and restricted scopes",
            "Scope-specific verification requirements",
            "Security assessment applicability",
            "Google Workspace administrator restrictions",
            "Refresh token behavior",
            "Least-privilege Drive file access",
        ],

        "brand_color": "#4285F4",

        "prebuilt": True,

        "priority": 3,
    },

    # ======================================
    # 4. NOTION
    # ======================================

    "notion": {

        "slug": "notion",

        "name": "Notion",

        "category": "Productivity",

        "description": (
            "Workspace platform for documents, "
            "knowledge management and structured "
            "information with integration APIs."
        ),

        "aliases": [
            "notion",
            "notion api",
            "notion oauth",
            "notion integration",
            "notion integrations",
        ],

        "official_domains": [
            "developers.notion.com",
            "www.notion.com",
            "www.notion.so",
        ],

        "documentation_url": (
            "https://developers.notion.com/"
            "docs/authorization"
        ),

        "sources": [
            {
                "title": "Notion authorization",
                "url": (
                    "https://developers.notion.com/"
                    "docs/authorization"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Getting started",
                "url": (
                    "https://developers.notion.com/"
                    "docs/getting-started"
                ),
                "topic": "app_registration",
            },
            {
                "title": "Integration capabilities",
                "url": (
                    "https://developers.notion.com/"
                    "reference/capabilities"
                ),
                "topic": "permissions",
            },
            {
                "title": "Create a token",
                "url": (
                    "https://developers.notion.com/"
                    "reference/create-a-token"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Notion API reference",
                "url": (
                    "https://developers.notion.com/"
                    "reference/intro"
                ),
                "topic": "agent_capabilities",
            },
        ],

        "research_topics": [
            "Internal integrations versus public integrations",
            "OAuth authorization for public integrations",
            "Integration capabilities and permissions",
            "Page and workspace access",
            "User-selected resource access",
            "Integration distribution requirements",
            "Authorized page and database operations",
        ],

        "brand_color": "#24292F",

        "prebuilt": True,

        "priority": 4,
    },

    # ======================================
    # 5. ASANA
    # ======================================

    "asana": {

        "slug": "asana",

        "name": "Asana",

        "category": "Project Management",

        "description": (
            "Work management platform providing "
            "APIs for projects, tasks, teams "
            "and collaboration workflows."
        ),

        "aliases": [
            "asana",
            "asana api",
            "asana oauth",
            "asana app",
            "asana integration",
        ],

        "official_domains": [
            "developers.asana.com",
            "asana.com",
            "help.asana.com",
        ],

        "documentation_url": (
            "https://developers.asana.com/docs/oauth"
        ),

        "sources": [
            {
                "title": "OAuth authorization",
                "url": (
                    "https://developers.asana.com/docs/oauth"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Authentication",
                "url": (
                    "https://developers.asana.com/"
                    "docs/authentication"
                ),
                "topic": "security",
            },
            {
                "title": "OAuth scopes",
                "url": (
                    "https://developers.asana.com/"
                    "docs/oauth-scopes"
                ),
                "topic": "permissions",
            },
            {
                "title": "Asana developer documentation",
                "url": (
                    "https://developers.asana.com/docs"
                ),
                "topic": "app_registration",
            },
            {
                "title": "Asana API reference",
                "url": (
                    "https://developers.asana.com/reference"
                ),
                "topic": "agent_capabilities",
            },
        ],

        "research_topics": [
            "Developer console application registration",
            "OAuth authorization code flow",
            "OAuth scope configuration",
            "Application distribution settings",
            "Workspace and organization restrictions",
            "Refresh token handling",
            "Task and project automation",
            "App directory submission applicability",
        ],

        "brand_color": "#F06A6A",

        "prebuilt": True,

        "priority": 5,
    },

    # ======================================
    # 6. LINEAR
    # ======================================

    "linear": {

        "slug": "linear",

        "name": "Linear",

        "category": "Project Management",

        "description": (
            "Issue tracking and product development "
            "platform with APIs for issues, projects, "
            "teams and engineering workflows."
        ),

        "aliases": [
            "linear",
            "linear api",
            "linear oauth",
            "linear app",
            "linear integration",
            "linear.app",
        ],

        "official_domains": [
            "linear.app",
        ],

        "documentation_url": (
            "https://linear.app/developers/oauth-2-0-authentication"
        ),

        "sources": [
            {
                "title": "OAuth 2.0 authentication",
                "url": (
                    "https://linear.app/developers/"
                    "oauth-2-0-authentication"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Linear developer documentation",
                "url": (
                    "https://linear.app/developers"
                ),
                "topic": "app_registration",
            },
            {
                "title": "GraphQL API",
                "url": (
                    "https://linear.app/developers/graphql"
                ),
                "topic": "agent_capabilities",
            },
            {
                "title": "Linear webhooks",
                "url": (
                    "https://linear.app/developers/webhooks"
                ),
                "topic": "agent_capabilities",
            },
        ],

        "research_topics": [
            "OAuth application registration",
            "OAuth scope configuration",
            "User actor versus application actor",
            "Workspace authorization",
            "Token lifecycle requirements",
            "GraphQL API permissions",
            "Agent issue management capabilities",
            "Integration directory requirements",
        ],

        "brand_color": "#5E6AD2",

        "prebuilt": True,

        "priority": 6,
    },

    # ======================================
    # 7. DISCORD
    # ======================================

    "discord": {

        "slug": "discord",

        "name": "Discord",

        "category": "Communication",

        "description": (
            "Community communication platform "
            "providing APIs for applications, bots, "
            "servers and messaging interactions."
        ),

        "aliases": [
            "discord",
            "discord api",
            "discord oauth",
            "discord app",
            "discord bot",
            "discord application",
        ],

        "official_domains": [
            "discord.com",
            "docs.discord.com",
            "support-dev.discord.com",
        ],

        "documentation_url": (
            "https://discord.com/developers/docs/topics/oauth2"
        ),

        "sources": [
            {
                "title": "Discord OAuth2",
                "url": (
                    "https://discord.com/developers/"
                    "docs/topics/oauth2"
                ),
                "topic": "oauth_flow",
            },
            {
                "title": "Discord application resource",
                "url": (
                    "https://discord.com/developers/"
                    "docs/resources/application"
                ),
                "topic": "app_registration",
            },
            {
                "title": "Discord permissions",
                "url": (
                    "https://discord.com/developers/"
                    "docs/topics/permissions"
                ),
                "topic": "permissions",
            },
            {
                "title": "Discord gateway",
                "url": (
                    "https://discord.com/developers/"
                    "docs/topics/gateway"
                ),
                "topic": "security",
            },
            {
                "title": "Discord developer support",
                "url": (
                    "https://support-dev.discord.com/hc/en-us"
                ),
                "topic": "approval",
            },
        ],

        "research_topics": [
            "OAuth application registration",
            "User OAuth scopes versus bot permissions",
            "User installation versus server installation",
            "Server administrator authorization",
            "Privileged gateway intents",
            "Bot verification applicability",
            "Application directory requirements",
            "Authorized messaging and interaction operations",
        ],

        "brand_color": "#5865F2",

        "prebuilt": True,

        "priority": 7,
    },

    # ======================================
    # 8. DROPBOX
    # ======================================

    "dropbox": {

        "slug": "dropbox",

        "name": "Dropbox",

        "category": "File Storage",

        "description": (
            "Cloud file storage platform "
            "providing APIs for files, folders, "
            "sharing and team integrations."
        ),

        "aliases": [
            "dropbox",
            "dropbox api",
            "dropbox oauth",
            "dropbox app",
            "dropbox integration",
            "drop box",
        ],

        "official_domains": [
            "docs.dropboxapi.com",
            "developers.dropbox.com",
            "www.dropbox.com",
            "dropbox.com",
            "dropbox.tech",
        ],

        "documentation_url": (
            "https://docs.dropboxapi.com/dropbox-api/docs/oauth"
        ),

        "sources": [
    {
        "title": "Dropbox OAuth Guide",
        "url": "https://docs.dropboxapi.com/dropbox-api/docs/oauth",
        "topic": "oauth_flow",
    },
    {
        "title": "Dropbox API Quickstart",
        "url": "https://docs.dropboxapi.com/dropbox-api/docs/get-started/quick-start",
        "topic": "app_registration",
    },
    {
        "title": "Dropbox Authorization Reference",
        "url": "https://docs.dropboxapi.com/dropbox-api/docs/get-started/authorization",
        "topic": "oauth_flow",
    },
    {
        "title": "Dropbox Developer Guide",
        "url": "https://docs.dropboxapi.com/dropbox-api/docs/developer-resources/developer-guide",
        "topic": "approval",
    },
    {
        "title": "Dropbox Developer Console",
        "url": "https://docs.dropboxapi.com/dropbox-api/docs/get-started/tutorial/app-console",
        "topic": "permissions",
    },
        ],
        "research_topics": [
            "Dropbox App Console registration",
            "Scoped application permissions",
            "App folder versus full Dropbox access",
            "Development versus production application status",
            "Production approval applicability",
            "Team administrator authorization",
            "Short-lived access tokens",
            "Refresh token handling",
            "Authorized file and folder operations",
        ],

        "brand_color": "#0061FF",

        "prebuilt": True,

        "priority": 8,
    },

    "linkedin": {
        "slug": "linkedin",
        "name": "LinkedIn",
        "category": "Professional Networking",
        "description": "Connect LinkedIn members with OpenID Connect, or publish to their profile with their consent.",
        "aliases": ["linkedin", "linked in", "linked-in", "linkedin oauth", "linkedin api", "linkedin.com", "www.linkedin.com"],
        "official_domains": ["learn.microsoft.com", "www.linkedin.com"],
        "exact_source_hosts": ["learn.microsoft.com", "www.linkedin.com"],
        "documentation_url": "https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow",
        "sources": [
            {
                "title": "LinkedIn 3-legged OAuth flow",
                "url": "https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow",
                "topic": "oauth_flow",
            },
            {
                "title": "Getting access to LinkedIn APIs",
                "url": "https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access",
                "topic": "approval",
            },
            {
                "title": "Sign In with LinkedIn using OpenID Connect",
                "url": "https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/sign-in-with-linkedin-v2",
                "topic": "permissions",
            },
            {
                "title": "Share on LinkedIn",
                "url": "https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin",
                "topic": "agent_capabilities",
            },
            {
                "title": "Create an app for a LinkedIn Page",
                "url": "https://www.linkedin.com/help/linkedin/answer/a1667239",
                "topic": "app_registration",
            },
            {
                "title": "Verify an app’s LinkedIn Page association",
                "url": "https://www.linkedin.com/help/billing/answer/a1665329",
                "topic": "approval",
            },
        ],
        "research_topics": ["Member sign-in", "User consent", "Optional member posting", "Self-service versus partner approval"],
        "brand_color": "#0A66C2",
        "prebuilt": True,
        "priority": 9,
    },

    "telegram": {
        "slug": "telegram",
        "name": "Telegram",
        "category": "Communication",
        "description": "Sign users in with Telegram OpenID Connect and request optional bot messaging consent.",
        "aliases": ["telegram", "telegram.org", "telegram login", "telegram oauth", "telegram bot api", "telegram bots"],
        "official_domains": ["core.telegram.org"],
        "documentation_url": "https://core.telegram.org/bots/telegram-login",
        "sources": [
            {"title": "Log In With Telegram", "url": "https://core.telegram.org/bots/telegram-login", "topic": "oauth_flow"},
            {"title": "Telegram Bot Tutorial", "url": "https://core.telegram.org/bots/tutorial", "topic": "limitations"},
        ],
        "research_topics": ["BotFather Allowed URLs", "OIDC scopes and token validation", "Bot API authentication"],
        "brand_color": "#229ED9",
        "prebuilt": True,
        "priority": 10,
    },

    "jira": {
        "slug": "jira",
        "name": "Jira",
        "category": "Project Management",
        "description": "Connect Jira Cloud sites with Atlassian OAuth 2.0 authorization code grants.",
        "aliases": ["jira", "jira cloud", "jira software", "jira oauth", "atlassian jira", "jira.com", "atlassian"],
        "official_domains": ["developer.atlassian.com"],
        "exact_source_hosts": ["developer.atlassian.com"],
        "documentation_url": "https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/",
        "sources": [
            {"title": "OAuth 2.0 (3LO) apps", "url": "https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/", "topic": "oauth_flow"},
            {"title": "Jira Cloud OAuth scopes", "url": "https://developer.atlassian.com/cloud/jira/platform/scopes-for-oauth-2-3LO-and-forge-apps/", "topic": "permissions"},
        ],
        "research_topics": ["Jira Cloud 3LO", "Site grants and cloud IDs", "Rotating refresh tokens", "Sharing and Atlassian review"],
        "brand_color": "#0052CC",
        "prebuilt": True,
        "priority": 11,
    },

    "spotify": {
        "slug": "spotify",
        "name": "Spotify",
        "category": "Music",
        "description": "Connect Spotify users to the Web API and plan for Personal and Business access requirements.",
        "aliases": ["spotify", "spotify.com", "spotify oauth", "spotify web api"],
        "official_domains": ["developer.spotify.com"],
        "documentation_url": "https://developer.spotify.com/documentation/web-api/tutorials/code-flow",
        "sources": [
            {"title": "Spotify authorization code flow", "url": "https://developer.spotify.com/documentation/web-api/tutorials/code-flow", "topic": "oauth_flow"},
            {"title": "Spotify Personal app setup", "url": "https://developer.spotify.com/personal/documentation/web-api/concepts/apps", "topic": "app_registration"},
            {"title": "Spotify access tiers", "url": "https://developer.spotify.com/personal/documentation/web-api/concepts/access-tiers", "topic": "approval"},
            {"title": "Spotify Business access", "url": "https://developer.spotify.com/business", "topic": "approval"},
            {"title": "Spotify Web API scopes", "url": "https://developer.spotify.com/personal/documentation/web-api/concepts/scopes", "topic": "permissions"},
            {"title": "Spotify redirect URIs", "url": "https://developer.spotify.com/personal/documentation/web-api/concepts/redirect_uri", "topic": "redirect_uri"},
            {"title": "Spotify Personal user management", "url": "https://developer.spotify.com/personal/documentation/web-api/concepts/user-management", "topic": "limitations"},
        ],
        "research_topics": ["Development Mode requirements", "Extended quota", "User scopes and redirect URIs"],
        "brand_color": "#1DB954",
        "prebuilt": True,
        "priority": 12,
    },
}


# ==========================================
# NORMALIZATION UTILITIES
# ==========================================

def normalize_provider_name(value: str) -> str:
    """
    Normalize provider names and aliases.

    Examples:
        Google Drive -> google drive
        google-drive -> google drive
        GITHUB_API -> github api
    """

    value = str(value or "").strip().lower()

    value = re.sub(
        r"[-_]+",
        " ",
        value,
    )

    value = re.sub(
        r"\s+",
        " ",
        value,
    )

    return value.strip()


# ==========================================
# ALIAS INDEX
# ==========================================

def build_alias_index() -> dict[str, str]:

    index = {}

    for slug, provider in PROVIDER_REGISTRY.items():

        names = [
            slug,
            provider["name"],
            *provider.get("aliases", []),
        ]

        for name in names:

            normalized = normalize_provider_name(
                name
            )

            if not normalized:
                continue

            existing = index.get(
                normalized
            )

            if existing and existing != slug:

                raise ValueError(
                    f"Duplicate provider alias: "
                    f"{normalized}"
                )

            index[normalized] = slug

    return index


ALIAS_INDEX = build_alias_index()


# ==========================================
# PROVIDER LOOKUP
# ==========================================

def resolve_provider_slug(
    provider_name: str,
) -> str | None:
    """
    Resolve a known provider name or alias
    to its canonical storage identifier.

    Unknown providers return None.
    """

    normalized = normalize_provider_name(
        provider_name
    )

    return ALIAS_INDEX.get(
        normalized
    )


def get_provider_config(
    provider_name: str,
) -> dict | None:
    """
    Return a copy of a registered provider.

    Returning a copy prevents callers from
    accidentally modifying the registry.
    """

    slug = resolve_provider_slug(
        provider_name
    )

    if slug is None:
        return None

    return deepcopy(
        PROVIDER_REGISTRY[slug]
    )


def is_registered_provider(
    provider_name: str,
) -> bool:

    return (
        resolve_provider_slug(provider_name)
        is not None
    )


def get_provider_display_name(
    provider_name: str,
) -> str:

    provider = get_provider_config(
        provider_name
    )

    if provider:

        return provider["name"]

    return str(
        provider_name or ""
    ).strip()


def get_provider_category(
    provider_name: str,
) -> str:

    provider = get_provider_config(
        provider_name
    )

    if provider:

        return provider["category"]

    return "Other"


# ==========================================
# RESEARCH PROVIDER IDENTIFIER
# ==========================================

def get_research_provider_name(
    provider_name: str,
) -> str:
    """
    Return the provider identifier expected
    by the existing Phase 3 RAG pipeline.

    Storage slug:
        google-drive

    Existing RAG identifier:
        google drive
    """

    provider = get_provider_config(
        provider_name
    )

    if provider:

        return normalize_provider_name(
            provider["name"]
        )

    return normalize_provider_name(
        provider_name
    )


# ==========================================
# DOCUMENTATION SOURCES
# ==========================================

def get_provider_sources(
    provider_name: str,
) -> list[dict]:

    provider = get_provider_config(
        provider_name
    )

    if not provider:
        return []

    return provider.get(
        "sources",
        [],
    )


def get_provider_source_urls(
    provider_name: str,
) -> list[str]:

    sources = get_provider_sources(
        provider_name
    )

    return list(
        dict.fromkeys(
            source["url"]

            for source in sources

            if source.get("url")
        )
    )


def get_provider_official_domains(
    provider_name: str,
) -> list[str]:

    provider = get_provider_config(
        provider_name
    )

    if not provider:
        return []

    return provider.get(
        "official_domains",
        [],
    )


def is_registered_official_url(
    provider_name: str,
    url: str,
) -> bool:
    """
    Validate a URL against the registered
    documentation host allowlist.

    This checks URL structure and host identity.
    It does not replace scraper-level SSRF
    protection or validate page content.
    """

    config = get_provider_config(provider_name) or {}
    domains = config.get("official_domains", [])

    if not domains:
        return False

    try:

        parsed = urlparse(
            url
        )

        if parsed.scheme.lower() != "https":
            return False

        if (
            parsed.username is not None
            or parsed.password is not None
        ):
            return False

        if parsed.port not in (
            None,
            443,
        ):
            return False

        hostname = (
            parsed.hostname or ""
        ).lower()

        if hostname in config.get("exact_source_hosts", []):
            return any(
                (parsed.scheme, hostname, parsed.path.rstrip("/"), parsed.query)
                == (source.scheme, source.hostname, source.path.rstrip("/"), source.query)
                for source in (urlparse(item["url"]) for item in config["sources"])
            )

        return hostname in domains

    except (
        ValueError,
        TypeError,
        AttributeError,
    ):

        return False


# ==========================================
# RESEARCH TOPICS
# ==========================================

def get_research_topics(
    provider_name: str,
) -> list[str]:

    provider = get_provider_config(
        provider_name
    )

    specific_topics = (
        provider.get("research_topics", [])
        if provider
        else []
    )

    return list(
        dict.fromkeys(
            DEFAULT_RESEARCH_TOPICS
            + specific_topics
        )
    )


# ==========================================
# PROVIDER LISTING
# ==========================================

def list_registered_providers(
    prebuilt_only: bool = False,
) -> list[dict]:

    providers = []

    for provider in PROVIDER_REGISTRY.values():

        if (
            prebuilt_only
            and not provider.get("prebuilt", False)
        ):
            continue

        providers.append(
            deepcopy(provider)
        )

    return sorted(
        providers,

        key=lambda provider: (
            provider.get("priority", 999),
            provider["name"].lower(),
        ),
    )


def list_prebuilt_providers() -> list[dict]:

    return list_registered_providers(
        prebuilt_only=True
    )


def list_provider_categories() -> list[str]:

    return sorted({
        provider["category"]

        for provider in PROVIDER_REGISTRY.values()
    })


# ==========================================
# PROVIDER SEARCH
# ==========================================

def search_registered_providers(
    query: str = "",
    category: str | None = None,
    prebuilt_only: bool = False,
) -> list[dict]:

    normalized_query = normalize_provider_name(
        query
    )

    normalized_category = normalize_provider_name(
        category
    )

    providers = list_registered_providers(
        prebuilt_only=prebuilt_only
    )

    results = []

    for provider in providers:

        if normalized_category:

            provider_category = (
                normalize_provider_name(
                    provider["category"]
                )
            )

            if provider_category != normalized_category:
                continue

        searchable_text = normalize_provider_name(
            " ".join([
                provider["slug"],
                provider["name"],
                provider["category"],
                provider["description"],
                *provider.get("aliases", []),
            ])
        )

        if (
            normalized_query
            and normalized_query not in searchable_text
        ):
            continue

        results.append(
            provider
        )

    return results


# ==========================================
# FRONTEND PROVIDER METADATA
# ==========================================

def get_provider_summary(
    provider_name: str,
) -> dict | None:
    """
    Lightweight provider metadata for
    the frontend integration library.

    prebuilt_enabled means the provider is
    configured for guide generation.

    It does not mean a guide already exists.
    """

    provider = get_provider_config(
        provider_name
    )

    if not provider:
        return None

    return {
        "slug": provider["slug"],

        "name": provider["name"],

        "category": provider["category"],

        "description": provider["description"],

        "documentation_url": (
            provider["documentation_url"]
        ),

        "brand_color": provider["brand_color"],

        "aliases": provider["aliases"],

        "prebuilt_enabled": provider["prebuilt"],

        "configured_source_count": len(
            provider["sources"]
        ),

        "priority": provider["priority"],

        "registry_version": REGISTRY_VERSION,

        "guide_schema_version": GUIDE_SCHEMA_VERSION,
    }


def list_provider_summaries(
    prebuilt_only: bool = False,
) -> list[dict]:

    return [
        get_provider_summary(
            provider["slug"]
        )

        for provider in list_registered_providers(
            prebuilt_only=prebuilt_only
        )
    ]


# ==========================================
# REGISTRY VALIDATION
# ==========================================

def validate_registry() -> list[str]:
    """
    Validate registry configuration.

    Checks:
        Required fields
        Unique provider identifiers
        Valid slugs
        Duplicate aliases
        Trusted HTTPS documentation URLs
        Duplicate source URLs
        Unique priorities
        Brand color format

    This function does not make HTTP requests.
    """

    errors = []

    required_fields = {
        "slug",
        "name",
        "category",
        "description",
        "aliases",
        "official_domains",
        "documentation_url",
        "sources",
        "research_topics",
        "brand_color",
        "prebuilt",
        "priority",
    }

    priorities = set()

    for slug, provider in PROVIDER_REGISTRY.items():

        missing = (
            required_fields
            - set(provider.keys())
        )

        if missing:

            errors.append(
                f"{slug}: missing fields "
                f"{sorted(missing)}"
            )

            continue

        if provider["slug"] != slug:

            errors.append(
                f"{slug}: inconsistent provider slug"
            )

        if not re.fullmatch(
            r"[a-z0-9]+(?:-[a-z0-9]+)*",
            slug,
        ):

            errors.append(
                f"{slug}: invalid slug format"
            )

        if not provider["name"].strip():

            errors.append(
                f"{slug}: empty provider name"
            )

        if not provider["official_domains"]:

            errors.append(
                f"{slug}: missing official domains"
            )

        if not provider["sources"]:

            errors.append(
                f"{slug}: missing documentation sources"
            )

        if not is_registered_official_url(
            slug,
            provider["documentation_url"],
        ):

            errors.append(
                f"{slug}: invalid primary documentation URL"
            )

        seen_urls = set()

        for source in provider["sources"]:

            url = source.get(
                "url",
                "",
            )

            if not source.get("title"):

                errors.append(
                    f"{slug}: source missing title"
                )

            if not source.get("topic"):

                errors.append(
                    f"{slug}: source missing topic"
                )

            if not is_registered_official_url(
                slug,
                url,
            ):

                errors.append(
                    f"{slug}: untrusted or invalid URL: {url}"
                )

            if url in seen_urls:

                errors.append(
                    f"{slug}: duplicate source URL: {url}"
                )

            seen_urls.add(
                url
            )

        priority = provider["priority"]

        if priority in priorities:

            errors.append(
                f"{slug}: duplicate priority {priority}"
            )

        priorities.add(
            priority
        )

        if not re.fullmatch(
            r"#[0-9a-fA-F]{6}",
            provider["brand_color"],
        ):

            errors.append(
                f"{slug}: invalid brand color"
            )

    try:

        build_alias_index()

    except ValueError as exc:

        errors.append(
            str(exc)
        )

    return errors


# ==========================================
# REGISTRY STATISTICS
# ==========================================

def get_registry_statistics() -> dict:

    providers = list_registered_providers()

    prebuilt = list_prebuilt_providers()

    source_count = sum(
        len(provider["sources"])

        for provider in providers
    )

    domains = {
        domain

        for provider in providers

        for domain in provider["official_domains"]
    }

    return {
        "registry_version": REGISTRY_VERSION,

        "guide_schema_version": GUIDE_SCHEMA_VERSION,

        "total_providers": len(providers),

        "prebuilt_enabled_providers": len(prebuilt),

        "total_categories": len(
            list_provider_categories()
        ),

        "configured_documentation_sources": (
            source_count
        ),

        "total_official_domains": len(domains),

        "total_aliases": len(ALIAS_INDEX),

        "validation_errors": validate_registry(),
    }


# ==========================================
# COMMAND-LINE ENTRY POINT
# ==========================================

if __name__ == "__main__":

    import json

    errors = validate_registry()

    if errors:

        print("Registry validation failed:")

        for error in errors:

            print(f" - {error}")

        raise SystemExit(1)

    print("=" * 60)
    print("APM INTEGRATIONS — PROVIDER REGISTRY")
    print("=" * 60)

    for provider in list_registered_providers():

        print(
            f"{provider['priority']}. "
            f"{provider['name']} "
            f"({provider['category']})"
        )

        print(
            f"   Slug: {provider['slug']}"
        )

        print(
            f"   Configured sources: "
            f"{len(provider['sources'])}"
        )

        print(
            f"   Prebuilt enabled: "
            f"{provider['prebuilt']}"
        )

        print()

    print("Registry statistics:")

    print(
        json.dumps(
            get_registry_statistics(),
            indent=2,
            ensure_ascii=False,
        )
    )

    print()
    print("Registry configuration validation passed.")
