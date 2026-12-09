
"""
APM Integrations dynamic documentation discovery.

Phase 5B:
- Discover documentation for registered and unknown providers.
- Generate provider-specific search queries.
- Rank documentation candidates without LLM inference.
- Reuse curated and session-confirmed sources.
- Preserve existing discovery interfaces.
- Never promote search results to official sources
  without matching an explicit curated trust policy.

Discovery does not fetch or ingest documentation.
Every selected source must be validated again by
the secure ingestion and scraping pipeline.
"""

from __future__ import annotations

import logging
import re

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from ddgs import DDGS

from app.guides.registry import (
    resolve_provider_slug,
    get_provider_config,
    get_provider_source_urls,
    get_provider_official_domains,
    list_registered_providers,
)

from app.rag.domain_registry import (
    CURATED_OFFICIAL_DOMAINS,
    CURATED_SHARED_PATHS,
    SourceRegistryError,
    UnsafeSourceError,
    normalize_provider_name,
    normalize_source_url,
    validate_session_id,
    classify_source,
    is_curated_official_source,
    get_confirmed_source_urls,
)


logger = logging.getLogger(__name__)


# ============================================================
# Configuration
# ============================================================

DEFAULT_MAX_SOURCES = 5

MAX_OFFICIAL_SOURCES = 12

MAX_CONFIRMED_SOURCES = 10

MAX_UNCONFIRMED_CANDIDATES = 8

MAX_SEARCH_QUERIES = 5

RESULTS_PER_QUERY = 6

MAX_TOTAL_CANDIDATES = 60

SEARCH_TIMEOUT_SECONDS = 12

MIN_UNCONFIRMED_SCORE = 15

MAX_TITLE_LENGTH = 300

MAX_SNIPPET_LENGTH = 1000


# ============================================================
# Exceptions
# ============================================================

class DiscoveryError(Exception):
    """Base documentation discovery exception."""


class InvalidDiscoveryRequest(DiscoveryError):
    """Invalid discovery request parameters."""


# ============================================================
# Date utilities
# ============================================================

def utc_now_iso() -> str:

    return datetime.now(
        timezone.utc
    ).isoformat()


# ============================================================
# Backward-compatible official domain mapping
# ============================================================

def build_official_domain_mapping() -> dict:

    mapping = {}

    for provider, domains in (
        CURATED_OFFICIAL_DOMAINS.items()
    ):

        mapping[provider] = sorted(domains)

    for config in list_registered_providers():

        slug = config["slug"]

        provider = normalize_provider_name(
            slug
        )

        domains = set(

            get_provider_official_domains(
                slug
            )
        )

        domains.update(

            mapping.get(
                provider,
                [],
            )
        )

        mapping[provider] = sorted(
            domains
        )

    return mapping


# Preserved for existing ingestion modules.
#
# This mapping is provided for compatibility only.
# Domain membership alone must not authorize a
# documentation fetch.

OFFICIAL_DOMAINS = (
    build_official_domain_mapping()
)


# ============================================================
# Provider-specific search profiles
# ============================================================

PROVIDER_SEARCH_PROFILES = {

    "slack": {

        "authentication": (
            "OAuth v2 bot scopes user scopes "
            "oauth.v2.access"
        ),

        "registration": (
            "create Slack app OAuth redirect URL"
        ),

        "approval": (
            "workspace administrator app approval "
            "Slack Marketplace review"
        ),
    },

    "github": {

        "authentication": (
            "OAuth Apps authorization code "
            "access token scopes"
        ),

        "registration": (
            "register OAuth App callback URL"
        ),

        "approval": (
            "organization OAuth app access "
            "restrictions approval"
        ),
    },

    "google drive": {

        "authentication": (
            "Google OAuth 2.0 Drive API "
            "authorization scopes drive.file"
        ),

        "registration": (
            "Google Cloud OAuth client ID "
            "consent screen redirect URI"
        ),

        "approval": (
            "sensitive restricted scopes "
            "OAuth verification security assessment"
        ),
    },

    "notion": {

        "authentication": (
            "public integration OAuth "
            "authorization token capabilities"
        ),

        "registration": (
            "create public integration "
            "redirect URI integration settings"
        ),

        "approval": (
            "public integration distribution "
            "workspace authorization review"
        ),
    },

    "asana": {

        "authentication": (
            "OAuth authorization code "
            "access token scopes"
        ),

        "registration": (
            "developer console register app "
            "redirect URL"
        ),

        "approval": (
            "app distribution administrator "
            "approval app directory"
        ),
    },

    "linear": {

        "authentication": (
            "OAuth 2.0 authorization "
            "access token scopes"
        ),

        "registration": (
            "OAuth application creation "
            "redirect URI"
        ),

        "approval": (
            "workspace application installation "
            "integration directory review"
        ),
    },

    "discord": {

        "authentication": (
            "OAuth2 authorization code "
            "bot scopes permissions"
        ),

        "registration": (
            "developer portal application "
            "OAuth2 redirect URI"
        ),

        "approval": (
            "application verification "
            "privileged intents approval"
        ),
    },

    "dropbox": {

        "authentication": (
            "OAuth 2.0 authorization code "
            "refresh token PKCE scopes"
        ),

        "registration": (
            "Dropbox App Console create app "
            "permissions redirect URI"
        ),

        "approval": (
            "development status production "
            "approval app review"
        ),
    },

    "whatsapp": {

        "authentication": (
            "WhatsApp Cloud API access tokens "
            "system user permissions authentication"
        ),

        "registration": (
            "WhatsApp Business Platform Meta app "
            "Cloud API setup embedded signup"
        ),

        "approval": (
            "WhatsApp business verification "
            "app review advanced access permissions"
        ),
    },

    "instagram": {

        "authentication": (
            "Instagram API access tokens "
            "Instagram Login permissions OAuth"
        ),

        "registration": (
            "Meta developer app Instagram "
            "API setup redirect URI"
        ),

        "approval": (
            "Instagram API app review "
            "advanced access business verification"
        ),
    },

    "facebook": {

        "authentication": (
            "Facebook Login OAuth "
            "Graph API access tokens permissions"
        ),

        "registration": (
            "Meta developer create app "
            "Facebook Login redirect URI"
        ),

        "approval": (
            "Meta app review advanced access "
            "business verification"
        ),
    },

    "telegram": {

        "authentication": (
            "Telegram Bot API BotFather "
            "bot token authentication"
        ),

        "registration": (
            "create Telegram bot BotFather "
            "bot token setup"
        ),

        "approval": (
            "Telegram bot permissions "
            "privacy mode administrator rights"
        ),
    },

    "spotify": {

        "authentication": (
            "Web API OAuth authorization code "
            "PKCE scopes access token"
        ),

        "registration": (
            "Spotify developer dashboard "
            "create app redirect URI"
        ),

        "approval": (
            "development mode extended quota "
            "application review"
        ),
    },

    "microsoft teams": {

        "authentication": (
            "Microsoft identity platform OAuth "
            "Microsoft Graph delegated permissions"
        ),

        "registration": (
            "Microsoft Entra app registration "
            "Teams application redirect URI"
        ),

        "approval": (
            "administrator consent Teams "
            "application publishing approval"
        ),
    },

    "shopify": {

        "authentication": (
            "Shopify app authentication "
            "OAuth access scopes access token"
        ),

        "registration": (
            "Shopify developer app creation "
            "installation configuration"
        ),

        "approval": (
            "Shopify app review distribution "
            "protected customer data access"
        ),
    },

    "salesforce": {

        "authentication": (
            "Salesforce OAuth connected app "
            "external client app scopes"
        ),

        "registration": (
            "external client app OAuth "
            "configuration callback URL"
        ),

        "approval": (
            "administrator approval "
            "OAuth policies security review"
        ),
    },

    "hubspot": {

        "authentication": (
            "HubSpot OAuth access token "
            "refresh token scopes"
        ),

        "registration": (
            "developer account create app "
            "OAuth redirect URL"
        ),

        "approval": (
            "app marketplace listing "
            "app certification requirements"
        ),
    },

    "zoom": {

        "authentication": (
            "Zoom OAuth app authorization "
            "access token scopes"
        ),

        "registration": (
            "Zoom developer marketplace "
            "create OAuth app redirect URL"
        ),

        "approval": (
            "Zoom app review publishing "
            "administrator preapproval"
        ),
    },

    "figma": {

        "authentication": (
            "Figma REST API OAuth "
            "access tokens scopes"
        ),

        "registration": (
            "Figma developer OAuth application "
            "callback URL"
        ),

        "approval": (
            "OAuth app publishing review "
            "organization permissions"
        ),
    },
}


DEFAULT_SEARCH_PROFILE = {

    "authentication": (
        "API authentication OAuth 2.0 "
        "access token API key permissions"
    ),

    "registration": (
        "developer portal create application "
        "integration setup redirect URI"
    ),

    "approval": (
        "application approval administrator consent "
        "provider verification app review"
    ),
}


# ============================================================
# Additional curated fallback URLs
# ============================================================

# These are candidate entry points, not guarantees
# that a page currently exists or can be scraped.
#
# Every URL still passes domain_registry trust
# classification before becoming eligible.

CURATED_FALLBACK_SOURCES = {

    "figma": [
        {
            "title": "Figma OAuth apps",
            "url": "https://developers.figma.com/docs/rest-api/oauth-apps/",
            "topic": "oauth_flow",
        },
        {
            "title": "Figma REST API scopes",
            "url": "https://developers.figma.com/docs/rest-api/scopes/",
            "topic": "permissions",
        },
    ],

    "whatsapp": [

        {
            "title": "WhatsApp Business Platform Overview",

            "url": (
                "https://developers.facebook.com/"
                "documentation/business-messaging/"
                "whatsapp/overview/"
            ),

            "topic": "app_registration",
        },

        {
            "title": "WhatsApp Business Platform Get Started",

            "url": (
                "https://developers.facebook.com/"
                "documentation/business-messaging/"
                "whatsapp/get-started/"
            ),

            "topic": "oauth_flow",
        },

        {
            "title": "Meta WhatsApp Postman Documentation",

            "url": (
                "https://www.postman.com/meta/"
                "whatsapp-business-platform/overview"
            ),

            "topic": "authentication",
        },
    ],

    "telegram": [

        {
            "title": "Telegram Bot API",

            "url": "https://core.telegram.org/bots/api",

            "topic": "authentication",
        },

        {
            "title": "Telegram Bot Features",

            "url": (
                "https://core.telegram.org/bots/features"
            ),

            "topic": "app_registration",
        },
    ],

    "spotify": [

        {
            "title": "Spotify Web API Authorization",

            "url": (
                "https://developer.spotify.com/"
                "documentation/web-api/concepts/"
                "authorization"
            ),

            "topic": "oauth_flow",
        },

        {
            "title": "Spotify Web API Scopes",

            "url": (
                "https://developer.spotify.com/"
                "documentation/web-api/concepts/scopes"
            ),

            "topic": "permissions",
        },
    ],

    "microsoft teams": [

        {
            "title": "Microsoft Identity Platform OAuth",

            "url": (
                "https://learn.microsoft.com/en-us/"
                "entra/identity-platform/"
                "v2-oauth2-auth-code-flow"
            ),

            "topic": "oauth_flow",
        },
    ],
}


# ============================================================
# Candidate ranking configuration
# ============================================================

AUTHENTICATION_TERMS = {

    "oauth": 10,

    "oauth2": 10,

    "oauth 2.0": 10,

    "authentication": 8,

    "authorization": 8,

    "access token": 8,

    "refresh token": 7,

    "api key": 6,

    "bot token": 7,

    "pkce": 7,

    "redirect uri": 7,

    "redirect url": 7,

    "callback url": 6,

    "authorization code": 8,

    "client credentials": 6,
}


REGISTRATION_TERMS = {

    "app registration": 9,

    "create app": 8,

    "create an app": 8,

    "register application": 8,

    "developer console": 7,

    "developer portal": 7,

    "app console": 7,

    "client id": 6,

    "client secret": 6,

    "getting started": 5,

    "quickstart": 5,

    "integration setup": 5,
}


PERMISSION_TERMS = {

    "scope": 8,

    "scopes": 8,

    "permissions": 8,

    "consent": 7,

    "administrator": 5,

    "admin approval": 8,

    "app review": 8,

    "verification": 6,

    "restricted scopes": 8,

    "sensitive scopes": 8,

    "production approval": 8,

    "advanced access": 6,

    "marketplace": 4,
}


DOCUMENTATION_TERMS = {

    "documentation": 6,

    "developer": 5,

    "developers": 5,

    "api reference": 7,

    "api guide": 6,

    "integration": 4,

    "reference": 4,
}


LOW_QUALITY_TERMS = {

    "buy now": 15,

    "pricing plans": 8,

    "coupon": 15,

    "discount": 10,

    "affiliate": 10,

    "download cracked": 30,

    "free followers": 20,

    "login page": 8,

    "job openings": 15,

    "careers": 12,
}


LOW_QUALITY_PATH_SEGMENTS = {

    "careers",

    "jobs",

    "pricing",

    "checkout",

    "cart",

    "login",

    "signin",

    "signup",

    "privacy",

    "cookies",
}


# ============================================================
# Request validation
# ============================================================

def validate_discovery_request(

    provider: str,

    max_sources: int,

    session_id: str | None = None,
) -> str:

    provider = normalize_provider_name(
        provider
    )

    if (

        type(max_sources) is not int

        or not 1 <= max_sources <= MAX_OFFICIAL_SOURCES
    ):

        raise InvalidDiscoveryRequest(

            f"max_sources must be between "
            f"1 and {MAX_OFFICIAL_SOURCES}"
        )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    return provider


# ============================================================
# Backward-compatible official URL validation
# ============================================================

def is_official_url(

    provider: str,

    url: str,
) -> bool:

    """
    Preserve the original discovery interface.

    This checks curated source policy, not
    network reachability or document correctness.
    """

    try:

        return is_curated_official_source(

            provider,

            url,
        )

    except SourceRegistryError:

        return False


# ============================================================
# Search query generation
# ============================================================

def get_search_profile(
    provider: str,
) -> dict:

    provider = normalize_provider_name(
        provider
    )

    return dict(

        PROVIDER_SEARCH_PROFILES.get(

            provider,

            DEFAULT_SEARCH_PROFILE,
        )
    )


def get_search_domains(
    provider: str,
) -> list[str]:

    provider = normalize_provider_name(
        provider
    )

    domains = list(

        OFFICIAL_DOMAINS.get(

            provider,

            [],
        )
    )

    # Add shared platforms only as search hints.
    # Actual trust is decided by path policies.

    shared_domains = (

        CURATED_SHARED_PATHS
        .get(provider, {})
        .keys()
    )

    domains.extend(
        shared_domains
    )

    return list(

        dict.fromkeys(domains)
    )


def build_search_queries(

    provider: str,

    max_queries: int = MAX_SEARCH_QUERIES,
) -> list[str]:

    provider = normalize_provider_name(
        provider
    )

    if (

        type(max_queries) is not int

        or not 1 <= max_queries <= MAX_SEARCH_QUERIES
    ):

        raise InvalidDiscoveryRequest(
            "Invalid search query limit"
        )

    profile = get_search_profile(
        provider
    )

    slug = resolve_provider_slug(
        provider
    )

    display_name = provider

    if slug:

        config = get_provider_config(
            slug
        )

        display_name = config.get(

            "name",

            provider,
        )

    # Provider names are quoted as search phrases.

    safe_name = display_name.replace(
        '"',
        "",
    )

    provider_phrase = f'"{safe_name}"'

    queries = [

        (
            f"{provider_phrase} official developer "
            f"documentation {profile['authentication']}"
        ),

        (
            f"{provider_phrase} official documentation "
            f"{profile['registration']}"
        ),

        (
            f"{provider_phrase} developer documentation "
            f"{profile['approval']}"
        ),
    ]

    domains = get_search_domains(
        provider
    )

    if domains:

        # Prefer the registered primary documentation
        # hostname when available.

        primary_domain = domains[0]

        if slug:

            config = get_provider_config(
                slug
            )

            primary_url = config.get(
                "documentation_url",
                "",
            )

            hostname = urlsplit(
                primary_url
            ).hostname

            if hostname in domains:

                primary_domain = hostname

        queries.insert(

            0,

            (
                f"site:{primary_domain} "
                f"{provider_phrase} "
                f"{profile['authentication']}"
            ),
        )

        queries.append(

            (
                f"site:{primary_domain} "
                f"{provider_phrase} "
                f"{profile['registration']} "
                "permissions"
            )
        )

    else:

        queries.append(

            (
                f"{provider_phrase} API reference "
                "authentication integration guide"
            )
        )

    return list(

        dict.fromkeys(queries)

    )[:max_queries]


# ============================================================
# Candidate text utilities
# ============================================================

def normalize_text(value: Any) -> str:

    if value is None:

        return ""

    value = str(value).lower()

    return " ".join(
        value.split()
    )


def clean_candidate_text(

    value: Any,

    max_length: int,
) -> str:

    if value is None:

        return ""

    value = str(value)

    value = re.sub(

        r"[\x00-\x1f\x7f]",

        " ",

        value,
    )

    return " ".join(

        value.split()

    )[:max_length]


def contains_term(

    text: str,

    term: str,
) -> bool:

    return bool(

        re.search(

            r"(?<!\w)"
            + re.escape(term)
            + r"(?!\w)",

            text,

            flags=re.IGNORECASE,
        )
    )


def calculate_term_score(

    text: str,

    terms: dict[str, int],

    maximum: int,
) -> int:

    score = sum(

        weight

        for term, weight in terms.items()

        if contains_term(
            text,
            term,
        )
    )

    return min(
        score,
        maximum,
    )


# ============================================================
# Candidate topic classification
# ============================================================

def infer_candidate_topic(
    candidate: dict,
) -> str:

    if candidate.get("topic"):

        return candidate["topic"]

    combined = normalize_text(

        " ".join([

            candidate.get("title", ""),

            candidate.get("snippet", ""),

            candidate.get("url", ""),
        ])
    )

    scores = {

        "oauth_flow": calculate_term_score(

            combined,

            AUTHENTICATION_TERMS,

            50,
        ),

        "app_registration": calculate_term_score(

            combined,

            REGISTRATION_TERMS,

            50,
        ),

        "permissions": calculate_term_score(

            combined,

            PERMISSION_TERMS,

            50,
        ),
    }

    approval_terms = {

        "app review": 10,

        "approval": 8,

        "verification": 8,

        "administrator consent": 10,

        "production status": 7,

        "marketplace review": 8,
    }

    scores["approval"] = calculate_term_score(

        combined,

        approval_terms,

        50,
    )

    if not any(
        scores.values()
    ):

        return "general"

    return max(

        scores,

        key=scores.get,
    )


# ============================================================
# Candidate ranking
# ============================================================

def rank_candidate(

    provider: str,

    candidate: dict,
) -> dict:

    provider = normalize_provider_name(
        provider
    )

    title = normalize_text(
        candidate.get("title")
    )

    snippet = normalize_text(
        candidate.get("snippet")
    )

    url = candidate["url"]

    parsed = urlsplit(url)

    hostname = parsed.hostname or ""

    path_text = normalize_text(

        parsed.path.replace(
            "-",
            " ",
        ).replace(
            "_",
            " ",
        ).replace(
            "/",
            " ",
        )
    )

    combined = " ".join([

        title,

        snippet,

        path_text,
    ])

    score = 0

    reasons = []

    trust = candidate.get(
        "trust_status",
        "unconfirmed",
    )

    origin = candidate.get(
        "origin",
        "search",
    )

    # Trust and relevance are separate concepts.
    # Relevance scoring never upgrades source trust.

    if trust == "official":

        score += 50

        reasons.append(
            "Matches curated official policy"
        )

    elif trust == "user_confirmed":

        score += 35

        reasons.append(
            "Confirmed in current session"
        )

    if origin == "registry":

        score += 25

        reasons.append(
            "Registered documentation source"
        )

    elif origin == "curated_fallback":

        score += 15

        reasons.append(
            "Curated fallback documentation"
        )

    elif origin == "session_registry":

        score += 15

        reasons.append(
            "Previously confirmed source"
        )

    provider_words = [

        word

        for word in provider.split()

        if len(word) > 1
    ]

    if contains_term(
        combined,
        provider,
    ):

        score += 15

        reasons.append(
            "Provider name matches"
        )

    elif provider_words and all(

        contains_term(
            combined,
            word,
        )

        for word in provider_words
    ):

        score += 10

    compact_provider = re.sub(

        r"[^a-z0-9]",

        "",

        provider,
    )

    compact_host = re.sub(

        r"[^a-z0-9]",

        "",

        hostname,
    )

    if (

        len(compact_provider) >= 4

        and compact_provider in compact_host
    ):

        score += 8

        reasons.append(
            "Provider name appears in hostname"
        )

    auth_score = calculate_term_score(

        combined,

        AUTHENTICATION_TERMS,

        25,
    )

    registration_score = calculate_term_score(

        combined,

        REGISTRATION_TERMS,

        20,
    )

    permission_score = calculate_term_score(

        combined,

        PERMISSION_TERMS,

        20,
    )

    documentation_score = calculate_term_score(

        combined,

        DOCUMENTATION_TERMS,

        15,
    )

    score += (

        auth_score

        + registration_score

        + permission_score

        + documentation_score
    )

    if auth_score:

        reasons.append(
            "Authentication-related content"
        )

    if registration_score:

        reasons.append(
            "Application registration content"
        )

    if permission_score:

        reasons.append(
            "Permissions or approval content"
        )

    path_segments = {

        segment.lower()

        for segment in parsed.path.split("/")

        if segment
    }

    if path_segments.intersection({

        "docs",

        "documentation",

        "developer",

        "developers",

        "api",

        "reference",
    }):

        score += 10

        reasons.append(
            "Documentation-like URL path"
        )

    penalty = calculate_term_score(

        combined,

        LOW_QUALITY_TERMS,

        40,
    )

    if path_segments.intersection(

        LOW_QUALITY_PATH_SEGMENTS
    ):

        penalty += 20

    if penalty:

        score -= penalty

        reasons.append(
            "Potentially irrelevant content"
        )

    result = dict(candidate)

    result["score"] = max(

        0,

        min(
            score,
            200,
        ),
    )

    result["ranking_reasons"] = reasons

    result["topic"] = infer_candidate_topic(
        result
    )

    return result


# ============================================================
# Candidate construction
# ============================================================

def build_candidate(

    provider: str,

    url: str,

    *,

    title: str = "",

    snippet: str = "",

    origin: str = "search",

    topic: str | None = None,

    search_query: str | None = None,

    session_id: str | None = None,
) -> dict:

    classification = classify_source(

        provider,

        url,

        session_id,

        resolve_dns=False,
    )

    candidate = {

        "provider": provider,

        "url": classification.get(
            "url",
            url,
        ),

        "title": clean_candidate_text(

            title or url,

            MAX_TITLE_LENGTH,
        ),

        "snippet": clean_candidate_text(

            snippet,

            MAX_SNIPPET_LENGTH,
        ),

        "hostname": classification.get(
            "hostname"
        ),

        "origin": origin,

        "topic": topic,

        "search_query": search_query,

        "trust_status": classification[
            "trust_status"
        ],

        "official": classification[
            "official"
        ],

        "eligible_for_research": classification[
            "eligible_for_research"
        ],

        "trust_reason": classification[
            "reason"
        ],

        "expires_at": classification.get(
            "expires_at"
        ),

        "discovered_at": utc_now_iso(),
    }

    if candidate["trust_status"] in {

        "blocked",

        "rejected",
    }:

        candidate["score"] = 0

        candidate["ranking_reasons"] = []

        return candidate

    return rank_candidate(

        provider,

        candidate,
    )


# ============================================================
# Registered source loading
# ============================================================

def load_registered_candidates(

    provider: str,

    session_id: str | None = None,
) -> list[dict]:

    slug = resolve_provider_slug(
        provider
    )

    if not slug:

        return []

    config = get_provider_config(
        slug
    )

    results = []

    for source in config.get(
        "sources",
        [],
    ):

        url = source.get("url")

        if not url:

            continue

        results.append(

            build_candidate(

                provider,

                url,

                title=source.get(
                    "title",
                    url,
                ),

                topic=source.get(
                    "topic"
                ),

                origin="registry",

                session_id=session_id,
            )
        )

    # Compatibility fallback if a registry entry
    # exposes URLs without source metadata.

    if not results:

        for url in get_provider_source_urls(
            slug
        ):

            results.append(

                build_candidate(

                    provider,

                    url,

                    origin="registry",

                    session_id=session_id,
                )
            )

    return results


# ============================================================
# Curated fallback loading
# ============================================================

def load_fallback_candidates(

    provider: str,

    session_id: str | None = None,
) -> list[dict]:

    results = []

    for source in CURATED_FALLBACK_SOURCES.get(

        provider,

        [],
    ):

        results.append(

            build_candidate(

                provider,

                source["url"],

                title=source.get(
                    "title",
                    "",
                ),

                topic=source.get(
                    "topic"
                ),

                origin="curated_fallback",

                session_id=session_id,
            )
        )

    return results


# ============================================================
# Previously confirmed source loading
# ============================================================

def load_confirmed_candidates(

    provider: str,

    session_id: str | None = None,
) -> list[dict]:

    if session_id is None:

        return []

    urls = get_confirmed_source_urls(

        provider,

        session_id,
    )

    results = []

    for url in urls[:MAX_CONFIRMED_SOURCES]:

        results.append(

            build_candidate(

                provider,

                url,

                origin="session_registry",

                session_id=session_id,
            )
        )

    return results


# ============================================================
# DDGS search
# ============================================================

def search_documentation(

    query: str,

    max_results: int = RESULTS_PER_QUERY,
) -> list[dict]:

    """
    Execute a bounded documentation search.

    Search snippets are discovery metadata only.
    They must never be treated as verified
    documentation evidence.
    """

    if not 1 <= max_results <= RESULTS_PER_QUERY:

        raise InvalidDiscoveryRequest(
            "Invalid search result limit"
        )

    results = DDGS(

        timeout=SEARCH_TIMEOUT_SECONDS,

    ).text(

        query,

        max_results=max_results,
    )

    candidates = []

    for result in results or []:

        if not isinstance(
            result,
            dict,
        ):

            continue

        url = (

            result.get("href")

            or result.get("url")
        )

        if not isinstance(
            url,
            str,
        ):

            continue

        candidates.append({

            "url": url,

            "title": clean_candidate_text(

                result.get("title"),

                MAX_TITLE_LENGTH,
            ),

            "snippet": clean_candidate_text(

                result.get("body")
                or result.get("snippet"),

                MAX_SNIPPET_LENGTH,
            ),

            "search_query": query,
        })

        if len(candidates) >= max_results:

            break

    return candidates


# ============================================================
# Candidate deduplication
# ============================================================

ORIGIN_PRIORITY = {

    "registry": 4,

    "session_registry": 3,

    "curated_fallback": 2,

    "search": 1,
}


def merge_candidates(

    existing: dict,

    incoming: dict,
) -> dict:

    existing_priority = ORIGIN_PRIORITY.get(

        existing.get("origin"),

        0,
    )

    incoming_priority = ORIGIN_PRIORITY.get(

        incoming.get("origin"),

        0,
    )

    if incoming_priority > existing_priority:

        preferred = dict(incoming)

        secondary = existing

    else:

        preferred = dict(existing)

        secondary = incoming

    if not preferred.get("snippet"):

        preferred["snippet"] = secondary.get(

            "snippet",

            "",
        )

    if (

        not preferred.get("title")

        or preferred["title"] == preferred["url"]
    ):

        preferred["title"] = secondary.get(

            "title",

            preferred["url"],
        )

    if not preferred.get("search_query"):

        preferred["search_query"] = secondary.get(
            "search_query"
        )

    return preferred


def deduplicate_candidates(

    provider: str,

    candidates: list[dict],
) -> list[dict]:

    unique = {}

    blocked = []

    for candidate in candidates:

        if candidate.get("trust_status") == "blocked":

            blocked.append(
                candidate
            )

            continue

        try:

            url = normalize_source_url(

                candidate["url"]
            )

        except UnsafeSourceError:

            continue

        candidate = dict(candidate)

        candidate["url"] = url

        if url in unique:

            unique[url] = merge_candidates(

                unique[url],

                candidate,
            )

        else:

            unique[url] = candidate

    results = []

    for candidate in unique.values():

        if candidate.get("trust_status") == "rejected":

            results.append(candidate)

        else:

            results.append(

                rank_candidate(

                    provider,

                    candidate,
                )
            )

    results.extend(
        blocked
    )

    return results


# ============================================================
# Candidate ordering and topic diversity
# ============================================================

def candidate_sort_key(
    candidate: dict,
) -> tuple:

    return (

        -candidate.get("score", 0),

        -ORIGIN_PRIORITY.get(

            candidate.get("origin"),

            0,
        ),

        candidate.get("url", ""),
    )


def select_diverse_candidates(

    candidates: list[dict],

    limit: int,
) -> list[dict]:

    """
    Prefer different documentation topics before
    filling remaining slots by relevance score.
    """

    ranked = sorted(

        candidates,

        key=candidate_sort_key,
    )

    selected = []

    selected_urls = set()

    preferred_topics = [

        "app_registration",

        "oauth_flow",

        "permissions",

        "approval",

        "security",

        "authentication",
    ]

    for topic in preferred_topics:

        if len(selected) >= limit:

            break

        for candidate in ranked:

            if candidate["url"] in selected_urls:

                continue

            if candidate.get("topic") != topic:

                continue

            selected.append(candidate)

            selected_urls.add(
                candidate["url"]
            )

            break

    for candidate in ranked:

        if len(selected) >= limit:

            break

        if candidate["url"] in selected_urls:

            continue

        selected.append(candidate)

        selected_urls.add(
            candidate["url"]
        )

    return selected


# ============================================================
# Candidate response serialization
# ============================================================

def serialize_candidate(
    candidate: dict,
) -> dict:

    return {

        "title": candidate.get("title"),

        "url": candidate.get("url"),

        # Backward compatibility with previous
        # discovery consumers.

        "body": candidate.get("snippet", ""),

        "snippet": candidate.get("snippet", ""),

        "hostname": candidate.get("hostname"),

        "topic": candidate.get("topic"),

        "score": candidate.get("score", 0),

        "origin": candidate.get("origin"),

        "trust_status": candidate.get("trust_status"),

        "official": candidate.get("official", False),

        "eligible_for_research": candidate.get(

            "eligible_for_research",

            False,
        ),

        "trust_reason": candidate.get("trust_reason"),

        "ranking_reasons": candidate.get(

            "ranking_reasons",

            [],
        ),

        "expires_at": candidate.get("expires_at"),

        "discovered_at": candidate.get("discovered_at"),
    }


# ============================================================
# Main documentation discovery function
# ============================================================

def discover_sources(

    provider: str,

    max_sources: int = DEFAULT_MAX_SOURCES,

    session_id: str | None = None,

    *,

    search_enabled: bool = True,
) -> dict:

    """
    Discover relevant documentation sources.

    Backward-compatible usage:

        discover_sources("slack")

    Session-scoped usage:

        discover_sources(
            "unknownapp",
            session_id=session_token,
        )

    Offline fallback usage:

        discover_sources(
            "github",
            search_enabled=False,
        )
    """

    provider = validate_discovery_request(

        provider,

        max_sources,

        session_id,
    )

    if type(search_enabled) is not bool:

        raise InvalidDiscoveryRequest(
            "search_enabled must be a boolean"
        )

    errors = []

    candidates = []

    queries = []

    search_attempts = 0

    successful_searches = 0

    failed_searches = 0

    raw_search_results = 0

    # --------------------------------------------------------
    # Stage 1: Load existing trusted sources
    # --------------------------------------------------------

    candidates.extend(

        load_registered_candidates(

            provider,

            session_id,
        )
    )

    candidates.extend(

        load_fallback_candidates(

            provider,

            session_id,
        )
    )

    candidates.extend(

        load_confirmed_candidates(

            provider,

            session_id,
        )
    )

    initial_candidate_count = len(
        candidates
    )

    # --------------------------------------------------------
    # Stage 2: Generate and execute search queries
    # --------------------------------------------------------

    if search_enabled:

        queries = build_search_queries(
            provider
        )

        for query in queries:

            if len(candidates) >= MAX_TOTAL_CANDIDATES:

                break

            search_attempts += 1

            try:

                results = search_documentation(

                    query,

                    max_results=RESULTS_PER_QUERY,
                )

                successful_searches += 1

            except Exception as exc:

                failed_searches += 1

                logger.warning(

                    "Documentation search failed "
                    "for provider=%s error=%s",

                    provider,

                    type(exc).__name__,
                )

                errors.append(

                    f"Search query {search_attempts} "
                    f"failed: {type(exc).__name__}"
                )

                # Avoid repeated requests when the
                # search backend is consistently failing.

                if (

                    failed_searches >= 2

                    and successful_searches == 0
                ):

                    break

                continue

            raw_search_results += len(
                results
            )

            for result in results:

                if len(candidates) >= MAX_TOTAL_CANDIDATES:

                    break

                # Do not swallow source registry or
                # session authorization failures.

                candidate = build_candidate(

                    provider,

                    result["url"],

                    title=result.get(
                        "title",
                        "",
                    ),

                    snippet=result.get(
                        "snippet",
                        "",
                    ),

                    origin="search",

                    search_query=query,

                    session_id=session_id,
                )

                candidates.append(
                    candidate
                )

    # --------------------------------------------------------
    # Stage 3: Deduplicate and classify candidates
    # --------------------------------------------------------

    candidates = deduplicate_candidates(

        provider,

        candidates,
    )

    official_candidates = [

        candidate

        for candidate in candidates

        if candidate["trust_status"] == "official"

        and candidate["eligible_for_research"]
    ]

    confirmed_candidates = [

        candidate

        for candidate in candidates

        if candidate["trust_status"] == "user_confirmed"

        and candidate["eligible_for_research"]
    ]

    unconfirmed_candidates = [

        candidate

        for candidate in candidates

        if candidate["trust_status"] == "unconfirmed"

        and candidate.get(
            "score",
            0,
        ) >= MIN_UNCONFIRMED_SCORE
    ]

    blocked_candidates = [

        candidate

        for candidate in candidates

        if candidate["trust_status"] == "blocked"
    ]

    rejected_candidates = [

        candidate

        for candidate in candidates

        if candidate["trust_status"] == "rejected"
    ]

    # --------------------------------------------------------
    # Stage 4: Select relevant sources
    # --------------------------------------------------------

    official_sources = select_diverse_candidates(

        official_candidates,

        max_sources,
    )

    confirmed_sources = select_diverse_candidates(

        confirmed_candidates,

        min(

            max_sources,

            MAX_CONFIRMED_SOURCES,
        ),
    )

    unconfirmed_sources = select_diverse_candidates(

        unconfirmed_candidates,

        MAX_UNCONFIRMED_CANDIDATES,
    )

    # --------------------------------------------------------
    # Stage 5: Determine discovery status
    # --------------------------------------------------------

    if official_sources or confirmed_sources:

        status = "success"

        if errors:

            status = "partial"

    elif unconfirmed_sources:

        status = "source_confirmation_required"

    elif errors:

        status = "failed"

    else:

        status = "no_sources"

    fallback_used = (

        initial_candidate_count > 0

        and (

            not search_enabled

            or successful_searches == 0

            or raw_search_results == 0
        )
    )

    # --------------------------------------------------------
    # Stage 6: Build backward-compatible response
    # --------------------------------------------------------

    return {

        "provider": provider,

        "status": status,

        "official_sources": [

            serialize_candidate(candidate)

            for candidate in official_sources
        ],

        "confirmed_sources": [

            serialize_candidate(candidate)

            for candidate in confirmed_sources
        ],

        "unconfirmed_candidates": [

            serialize_candidate(candidate)

            for candidate in unconfirmed_sources
        ],

        "eligible_sources": [

            serialize_candidate(candidate)

            for candidate in (

                official_sources

                + confirmed_sources
            )
        ],

        "blocked_candidates": [

            {

                "url": clean_candidate_text(

                    candidate.get("url"),

                    2048,
                ),

                "trust_status": "blocked",

                "reason": candidate.get(
                    "trust_reason"
                ),
            }

            for candidate in blocked_candidates[:8]
        ],

        "rejected_count": len(
            rejected_candidates
        ),

        "errors": errors,

        "source_confirmation_required": (

            not official_sources

            and not confirmed_sources

            and bool(unconfirmed_sources)
        ),

        "has_unconfirmed_candidates": bool(
            unconfirmed_sources
        ),

        "session_scoped": (
            session_id is not None
        ),

        "fallback_used": fallback_used,

        "statistics": {

            "registered_provider": bool(

                resolve_provider_slug(
                    provider
                )
            ),

            "search_enabled": search_enabled,

            "search_attempts": search_attempts,

            "successful_searches": successful_searches,

            "failed_searches": failed_searches,

            "raw_search_results": raw_search_results,

            "total_unique_candidates": len(candidates),

            "official_candidates": len(
                official_candidates
            ),

            "confirmed_candidates": len(
                confirmed_candidates
            ),

            "unconfirmed_candidates": len(
                unconfirmed_candidates
            ),

            "blocked_candidates": len(
                blocked_candidates
            ),

            "rejected_candidates": len(
                rejected_candidates
            ),

            "selected_official_sources": len(
                official_sources
            ),

            "selected_confirmed_sources": len(
                confirmed_sources
            ),
        },

        "search_queries": queries,

        "discovered_at": utc_now_iso(),

        "limitations": [

            (
                "Search results and snippets are "
                "discovery metadata, not verified evidence."
            ),

            (
                "Official classification indicates a "
                "curated trust-policy match, not proof "
                "that the page is current or accessible."
            ),

            (
                "User-confirmed sources are session-scoped "
                "and are not globally official."
            ),

            (
                "All selected sources require fresh "
                "security validation before ingestion."
            ),
        ],
    }


# ============================================================
# Offline source discovery
# ============================================================

def discover_cached_sources(

    provider: str,

    session_id: str | None = None,

    max_sources: int = DEFAULT_MAX_SOURCES,
) -> dict:

    return discover_sources(

        provider,

        max_sources=max_sources,

        session_id=session_id,

        search_enabled=False,
    )


# ============================================================
# Discovery health
# ============================================================

def get_discovery_health() -> dict:

    """
    Configuration health only.

    Does not make an external search request.
    """

    return {

        "status": "configured",

        "search_backend": "DDGS",

        "registered_providers": len(

            list_registered_providers()
        ),

        "official_domain_policies": len(
            OFFICIAL_DOMAINS
        ),

        "provider_search_profiles": len(
            PROVIDER_SEARCH_PROFILES
        ),

        "curated_fallback_providers": len(
            CURATED_FALLBACK_SOURCES
        ),

        "maximum_search_queries": MAX_SEARCH_QUERIES,

        "results_per_query": RESULTS_PER_QUERY,

        "maximum_total_candidates": MAX_TOTAL_CANDIDATES,

        "llm_required": False,

        "checked_at": utc_now_iso(),
    }


# ============================================================
# Command-line diagnostics
# ============================================================

if __name__ == "__main__":

    import argparse
    import json

    parser = argparse.ArgumentParser(

        description=(
            "APM Integrations documentation discovery"
        )
    )

    parser.add_argument(

        "provider",

        nargs="?",
    )

    parser.add_argument(

        "--max-sources",

        type=int,

        default=DEFAULT_MAX_SOURCES,
    )

    parser.add_argument(

        "--offline",

        action="store_true",

        help=(
            "Use curated sources without external search"
        ),
    )

    parser.add_argument(

        "--queries-only",

        action="store_true",
    )

    parser.add_argument(

        "--health",

        action="store_true",
    )

    args = parser.parse_args()

    if args.health:

        result = get_discovery_health()

    elif not args.provider:

        parser.error(
            "A provider name is required"
        )

    elif args.queries_only:

        result = {

            "provider": normalize_provider_name(
                args.provider
            ),

            "queries": build_search_queries(
                args.provider
            ),
        }

    else:

        result = discover_sources(

            args.provider,

            max_sources=args.max_sources,

            search_enabled=not args.offline,
        )

    print(

        json.dumps(

            result,

            indent=2,

            ensure_ascii=False,
        )
    )
