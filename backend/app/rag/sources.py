
"""
APM Integrations unified documentation source resolver.

Phase 5B:
- Registered provider compatibility.
- Dynamic official documentation resolution.
- Persistent session-confirmed source reuse.
- Independent source trust revalidation.
- URL normalization and deduplication.
- Rejected, blocked, revoked and expired source filtering.
- Separate shared and session storage scopes.
- Backward compatibility with existing get_sources() callers.

This module does not fetch documents, generate embeddings,
invoke an LLM or write document chunks to the database.

Network security must be enforced again by the scraper
immediately before every request and redirect.
"""

from __future__ import annotations

import logging

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Iterable
from urllib.parse import urlsplit

from app.guides.registry import (
    resolve_provider_slug,
    get_provider_config,
    get_provider_source_urls,
    list_registered_providers,
)

from app.rag.domain_registry import (
    SourceRegistryError,
    UnsafeSourceError,
    normalize_provider_name,
    normalize_source_url,
    validate_session_id,
    classify_source,
    is_curated_official_source,
    get_confirmed_source_urls,
)

from app.rag.discovery import (
    CURATED_FALLBACK_SOURCES,
    discover_sources,
)


logger = logging.getLogger(__name__)


# ============================================================
# Configuration
# ============================================================

DEFAULT_MAX_SOURCES = 8

MAX_SHARED_SOURCES = 12

MAX_SESSION_SOURCES = 10

MAX_TOTAL_SOURCES = 22

MAX_INPUT_CANDIDATES = 100

MAX_URL_LENGTH = 2048

MAX_TITLE_LENGTH = 300

MAX_TOPIC_LENGTH = 100

MAX_EXCLUDED_SOURCES = 30


TRUST_OFFICIAL = "official"

TRUST_USER_CONFIRMED = "user_confirmed"

TRUST_UNCONFIRMED = "unconfirmed"

TRUST_REJECTED = "rejected"

TRUST_BLOCKED = "blocked"


SCOPE_SHARED = "shared"

SCOPE_SESSION = "session"


ELIGIBLE_TRUST_STATUSES = {
    TRUST_OFFICIAL,
    TRUST_USER_CONFIRMED,
}


ORIGIN_PRIORITY = {
    "registry": 5,
    "session_registry": 4,
    "curated_fallback": 3,
    "discovery": 2,
    "explicit": 1,
}


# ============================================================
# Exceptions
# ============================================================

class SourceResolutionError(Exception):
    """Base source resolution exception."""


class InvalidSourceRequest(SourceResolutionError):
    """Invalid source resolution parameters."""


class SourceAccessDenied(SourceResolutionError):
    """The requested source is not authorized."""


# ============================================================
# Date utilities
# ============================================================

def utc_now() -> datetime:

    return datetime.now(timezone.utc)


def utc_now_iso() -> str:

    return utc_now().isoformat()


def parse_timestamp(
    value: str | datetime | None,
) -> datetime | None:

    if value is None:

        return None

    if isinstance(value, datetime):

        parsed = value

    elif isinstance(value, str):

        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

    else:

        raise ValueError(
            "Invalid timestamp type"
        )

    if parsed.tzinfo is None:

        raise ValueError(
            "Timestamp must include timezone"
        )

    return parsed.astimezone(
        timezone.utc
    )


def is_expired(
    expires_at: str | datetime | None,
) -> bool:

    if expires_at is None:

        return False

    try:

        expiration = parse_timestamp(
            expires_at
        )

    except (ValueError, TypeError, OverflowError):

        # Fail closed when an expiration value
        # cannot be interpreted safely.

        return True

    return expiration <= utc_now()


# ============================================================
# Input validation
# ============================================================

def validate_source_limit(
    value: int,
    maximum: int,
    field_name: str,
) -> int:

    if (
        type(value) is not int
        or not 0 <= value <= maximum
    ):

        raise InvalidSourceRequest(
            f"{field_name} must be between "
            f"0 and {maximum}"
        )

    return value


def validate_resolution_request(
    provider: str,
    session_id: str | None = None,
    max_shared_sources: int = DEFAULT_MAX_SOURCES,
    max_session_sources: int = MAX_SESSION_SOURCES,
) -> str:

    provider = normalize_provider_name(
        provider
    )

    if not provider:

        raise InvalidSourceRequest(
            "Provider name is required"
        )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    validate_source_limit(
        max_shared_sources,
        MAX_SHARED_SOURCES,
        "max_shared_sources",
    )

    validate_source_limit(
        max_session_sources,
        MAX_SESSION_SOURCES,
        "max_session_sources",
    )

    if (
        max_shared_sources
        + max_session_sources
        > MAX_TOTAL_SOURCES
    ):

        raise InvalidSourceRequest(
            "Combined source limit exceeded"
        )

    return provider


# ============================================================
# Text utilities
# ============================================================

def clean_text(
    value: Any,
    maximum: int,
) -> str:

    if value is None:

        return ""

    return " ".join(
        str(value).split()
    )[:maximum]


def safe_score(value: Any) -> int:

    try:

        return max(
            0,
            min(int(value), 200),
        )

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return 0


# ============================================================
# Registered provider compatibility
# ============================================================

def get_registered_source_records(
    provider: str,
) -> list[dict]:

    provider = normalize_provider_name(
        provider
    )

    slug = resolve_provider_slug(
        provider
    )

    if not slug:

        return []

    config = get_provider_config(
        slug
    )

    records = []

    for source in config.get(
        "sources",
        [],
    ):

        if not isinstance(
            source,
            dict,
        ):

            continue

        url = source.get("url")

        if not isinstance(url, str):

            continue

        records.append({

            "url": url,

            "title": source.get(
                "title",
                url,
            ),

            "topic": source.get(
                "topic",
                "general",
            ),

            "origin": "registry",

            "score": 0,
        })

    # Compatibility with registry versions
    # exposing only documentation URLs.

    if not records:

        for url in get_provider_source_urls(
            slug
        ):

            records.append({

                "url": url,

                "title": url,

                "topic": "general",

                "origin": "registry",

                "score": 0,
            })

    return records


def get_fallback_source_records(
    provider: str,
) -> list[dict]:

    provider = normalize_provider_name(
        provider
    )

    records = []

    for source in CURATED_FALLBACK_SOURCES.get(
        provider,
        [],
    ):

        records.append({

            "url": source["url"],

            "title": source.get(
                "title",
                source["url"],
            ),

            "topic": source.get(
                "topic",
                "general",
            ),

            "origin": "curated_fallback",

            "score": 0,
        })

    return records


# ============================================================
# Legacy static source mapping
# ============================================================

def build_provider_sources() -> dict[str, list[str]]:

    mapping = {}

    for config in list_registered_providers():

        provider = normalize_provider_name(
            config["slug"]
        )

        mapping[provider] = list(

            dict.fromkeys(

                get_provider_source_urls(
                    config["slug"]
                )
            )
        )

    for provider, sources in (
        CURATED_FALLBACK_SOURCES.items()
    ):

        provider = normalize_provider_name(
            provider
        )

        urls = [

            source["url"]

            for source in sources

            if isinstance(
                source.get("url"),
                str,
            )
        ]

        mapping[provider] = list(

            dict.fromkeys(

                mapping.get(provider, [])
                + urls
            )
        )

    return mapping


# Retained for older ingestion modules and diagnostics.
#
# IMPORTANT:
# This is configuration metadata, not an authorization list.
# Actual ingestion must use resolve_sources().

PROVIDER_SOURCES = build_provider_sources()


# ============================================================
# Session-confirmed sources
# ============================================================

def get_session_source_records(
    provider: str,
    session_id: str | None = None,
) -> list[dict]:

    if session_id is None:

        return []

    provider = normalize_provider_name(
        provider
    )

    validate_session_id(
        session_id
    )

    urls = get_confirmed_source_urls(
        provider,
        session_id,
    )

    records = []

    for url in urls[:MAX_INPUT_CANDIDATES]:

        if not isinstance(url, str):

            continue

        records.append({

            "url": url,

            "title": url,

            "topic": "general",

            "origin": "session_registry",

            "score": 0,
        })

    return records


# ============================================================
# Discovery response compatibility
# ============================================================

def extract_discovered_source_records(
    provider: str,
    discovery_result: dict | None,
) -> list[dict]:

    if discovery_result is None:

        return []

    if not isinstance(
        discovery_result,
        dict,
    ):

        raise InvalidSourceRequest(
            "discovery_result must be a dictionary"
        )

    provider = normalize_provider_name(
        provider
    )

    discovered_provider = discovery_result.get(
        "provider"
    )

    if discovered_provider is not None:

        if normalize_provider_name(
            discovered_provider
        ) != provider:

            raise InvalidSourceRequest(
                "Discovery provider does not match "
                "requested provider"
            )

    records = []

    # These fields are candidate inputs only.
    # Their trust labels are never authoritative.

    fields = (
        "official_sources",
        "confirmed_sources",
        "eligible_sources",
        "unconfirmed_candidates",
    )

    for field in fields:

        sources = discovery_result.get(
            field,
            [],
        )

        if not isinstance(
            sources,
            list,
        ):

            continue

        for source in sources:

            if len(records) >= MAX_INPUT_CANDIDATES:

                return records

            if isinstance(source, str):

                source = {
                    "url": source,
                }

            if not isinstance(source, dict):

                continue

            url = source.get("url")

            if not isinstance(url, str):

                continue

            records.append({

                "url": url,

                "title": source.get(
                    "title",
                    url,
                ),

                "topic": source.get(
                    "topic",
                    "general",
                ),

                "origin": "discovery",

                "score": safe_score(
                    source.get("score", 0)
                ),
            })

    return records


# ============================================================
# Explicit URL compatibility
# ============================================================

def extract_explicit_source_records(
    discovered_urls: Iterable[str | dict] | None,
) -> list[dict]:

    if discovered_urls is None:

        return []

    if isinstance(
        discovered_urls,
        (str, bytes, dict),
    ):

        raise InvalidSourceRequest(
            "discovered_urls must be a collection "
            "of URLs or source dictionaries"
        )

    records = []

    for index, item in enumerate(
        discovered_urls
    ):

        if index >= MAX_INPUT_CANDIDATES:

            raise InvalidSourceRequest(
                "Too many explicit source candidates"
            )

        if isinstance(item, str):

            records.append({

                "url": item,

                "title": item,

                "topic": "general",

                "origin": "explicit",

                "score": 0,
            })

        elif isinstance(item, dict):

            url = item.get("url")

            if not isinstance(url, str):

                continue

            records.append({

                "url": url,

                "title": item.get(
                    "title",
                    url,
                ),

                "topic": item.get(
                    "topic",
                    "general",
                ),

                "origin": "explicit",

                "score": safe_score(
                    item.get("score", 0)
                ),
            })

    return records


# ============================================================
# Candidate deduplication
# ============================================================

def candidate_priority(
    candidate: dict,
) -> tuple:

    return (

        ORIGIN_PRIORITY.get(
            candidate.get("origin"),
            0,
        ),

        safe_score(
            candidate.get("score", 0)
        ),
    )


def merge_candidate_metadata(
    existing: dict,
    incoming: dict,
) -> dict:

    if candidate_priority(
        incoming
    ) > candidate_priority(existing):

        preferred = dict(incoming)

        secondary = existing

    else:

        preferred = dict(existing)

        secondary = incoming

    if (
        not preferred.get("title")
        or preferred["title"] == preferred["url"]
    ):

        preferred["title"] = secondary.get(
            "title",
            preferred["url"],
        )

    if preferred.get("topic") in {
        None,
        "",
        "general",
    }:

        preferred["topic"] = secondary.get(
            "topic",
            "general",
        )

    preferred["score"] = max(

        safe_score(
            preferred.get("score", 0)
        ),

        safe_score(
            secondary.get("score", 0)
        ),
    )

    return preferred


def build_excluded_source(
    url: str,
    reason: str,
    trust_status: str = TRUST_BLOCKED,
    title: str = "",
    origin: str = "",
) -> dict:

    return {

        "url": clean_text(
            url,
            MAX_URL_LENGTH,
        ),

        "title": clean_text(
            title,
            MAX_TITLE_LENGTH,
        ),

        "origin": origin,

        "trust_status": trust_status,

        "eligible_for_research": False,

        "reason": reason,
    }


def deduplicate_source_records(
    records: list[dict],
) -> tuple[list[dict], list[dict]]:

    unique = {}

    excluded = []

    for record in records:

        url = record.get("url")

        if not isinstance(url, str):

            continue

        if len(url) > MAX_URL_LENGTH:

            excluded.append(

                build_excluded_source(

                    url,

                    "URL exceeds maximum length",

                    origin=record.get(
                        "origin",
                        "",
                    ),
                )
            )

            continue

        try:

            normalized_url = normalize_source_url(
                url
            )

        except UnsafeSourceError:

            excluded.append(

                build_excluded_source(

                    url,

                    "Invalid or unsafe source URL",

                    origin=record.get(
                        "origin",
                        "",
                    ),
                )
            )

            continue

        candidate = dict(record)

        candidate["url"] = normalized_url

        if normalized_url in unique:

            unique[normalized_url] = (
                merge_candidate_metadata(

                    unique[normalized_url],

                    candidate,
                )
            )

        else:

            unique[normalized_url] = candidate

    return (
        list(unique.values()),
        excluded,
    )


# ============================================================
# Independent trust revalidation
# ============================================================

def resolve_source(
    provider: str,
    source: str | dict,
    session_id: str | None = None,
    *,
    resolve_dns: bool = False,
) -> dict:

    """
    Resolve a single candidate into an authorized
    source record or an excluded source record.

    Caller-supplied trust metadata is ignored.

    resolve_dns=False is suitable for planning.
    It is not sufficient authorization to fetch.
    """

    provider = normalize_provider_name(
        provider
    )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    if type(resolve_dns) is not bool:

        raise InvalidSourceRequest(
            "resolve_dns must be a boolean"
        )

    if isinstance(source, str):

        source = {
            "url": source,
            "origin": "explicit",
        }

    if not isinstance(source, dict):

        raise InvalidSourceRequest(
            "Invalid source record"
        )

    url = source.get("url")

    if not isinstance(url, str):

        raise InvalidSourceRequest(
            "Source URL is required"
        )

    origin = source.get(
        "origin",
        "explicit",
    )

    title = clean_text(
        source.get("title", url),
        MAX_TITLE_LENGTH,
    )

    topic = clean_text(
        source.get("topic", "general"),
        MAX_TOPIC_LENGTH,
    )

    if len(url) > MAX_URL_LENGTH:

        return build_excluded_source(

            url,

            "URL exceeds maximum length",

            title=title,

            origin=origin,
        )

    try:

        normalized_url = normalize_source_url(
            url
        )

        classification = classify_source(

            provider,

            normalized_url,

            session_id,

            resolve_dns=resolve_dns,
        )

    except UnsafeSourceError:

        return build_excluded_source(

            url,

            "Source failed security validation",

            title=title,

            origin=origin,
        )

    # Registry/database failures are intentionally
    # not converted into successful authorization.

    trust_status = classification.get(
        "trust_status",
        TRUST_BLOCKED,
    )

    eligible = classification.get(
        "eligible_for_research",
        False,
    ) is True

    expires_at = classification.get(
        "expires_at"
    )

    reason = classification.get(
        "reason",
        "Source authorization not established",
    )

    if (
        trust_status not in ELIGIBLE_TRUST_STATUSES
        or not eligible
    ):

        return build_excluded_source(

            normalized_url,

            reason,

            trust_status=trust_status,

            title=title,

            origin=origin,
        )

    # --------------------------------------------------------
    # Official sources
    # --------------------------------------------------------

    if trust_status == TRUST_OFFICIAL:

        if not is_curated_official_source(
            provider,
            normalized_url,
        ):

            return build_excluded_source(

                normalized_url,

                "Official source policy mismatch",

                trust_status=TRUST_BLOCKED,

                title=title,

                origin=origin,
            )

        storage_scope = SCOPE_SHARED

        storage_session_id = None

        expires_at = None

        official = True

    # --------------------------------------------------------
    # User-confirmed sources
    # --------------------------------------------------------

    else:

        if session_id is None:

            return build_excluded_source(

                normalized_url,

                "Session approval is required",

                trust_status=TRUST_UNCONFIRMED,

                title=title,

                origin=origin,
            )

        if is_expired(expires_at):

            return build_excluded_source(

                normalized_url,

                "Source approval has expired",

                trust_status=TRUST_UNCONFIRMED,

                title=title,

                origin=origin,
            )

        # Independently check the active persistent
        # approvals for this provider and session.
        #
        # This prevents relying solely on stale
        # discovery metadata.

        active_urls = set()

        for approved_url in get_confirmed_source_urls(

            provider,

            session_id,
        ):

            try:

                active_urls.add(

                    normalize_source_url(
                        approved_url
                    )
                )

            except UnsafeSourceError:

                continue

        if normalized_url not in active_urls:

            return build_excluded_source(

                normalized_url,

                "Source approval is missing, "
                "expired or revoked",

                trust_status=TRUST_UNCONFIRMED,

                title=title,

                origin=origin,
            )

        storage_scope = SCOPE_SESSION

        storage_session_id = session_id

        official = False

    # --------------------------------------------------------
    # Authorized source record
    # --------------------------------------------------------

    return {

        "provider": provider,

        "url": normalized_url,

        "title": title or normalized_url,

        "hostname": urlsplit(
            normalized_url
        ).hostname,

        "topic": topic or "general",

        "origin": origin,

        "score": safe_score(
            source.get("score", 0)
        ),

        "trust_status": trust_status,

        "official": official,

        "eligible_for_research": True,

        "trust_reason": reason,

        "storage_scope": storage_scope,

        "session_id": storage_session_id,

        "expires_at": (

            expires_at.isoformat()

            if isinstance(expires_at, datetime)

            else expires_at
        ),

        "publication_eligible": official,

        "resolved_at": utc_now_iso(),
    }


# ============================================================
# Source selection
# ============================================================

PREFERRED_TOPICS = (

    "app_registration",

    "oauth_flow",

    "permissions",

    "approval",

    "redirect_uri",

    "security",

    "authentication",
)


def source_sort_key(
    source: dict,
) -> tuple:

    return (

        -ORIGIN_PRIORITY.get(
            source.get("origin"),
            0,
        ),

        -safe_score(
            source.get("score", 0)
        ),

        source.get("url", ""),
    )


def select_sources(
    sources: list[dict],
    limit: int,
) -> list[dict]:

    if limit <= 0:

        return []

    ranked = sorted(
        sources,
        key=source_sort_key,
    )

    selected = []

    selected_urls = set()

    # Preserve topic diversity before filling
    # remaining slots with ranked sources.

    for topic in PREFERRED_TOPICS:

        if len(selected) >= limit:

            break

        for source in ranked:

            if source["url"] in selected_urls:

                continue

            if source.get("topic") != topic:

                continue

            selected.append(source)

            selected_urls.add(
                source["url"]
            )

            break

    for source in ranked:

        if len(selected) >= limit:

            break

        if source["url"] in selected_urls:

            continue

        selected.append(source)

        selected_urls.add(
            source["url"]
        )

    return selected


# ============================================================
# Main unified source resolver
# ============================================================

def resolve_sources(
    provider: str,
    discovered_urls: Iterable[str | dict] | None = None,
    session_id: str | None = None,
    *,
    discovery_result: dict | None = None,
    include_discovery: bool = False,
    search_enabled: bool = True,
    include_registered: bool = True,
    include_fallback: bool = True,
    include_confirmed: bool = True,
    resolve_dns: bool = False,
    max_shared_sources: int = DEFAULT_MAX_SOURCES,
    max_session_sources: int = MAX_SESSION_SOURCES,
) -> dict:

    """
    Resolve all eligible sources for a provider.

    Shared sources:
        Curated official documentation.

    Session sources:
        Documentation with active user confirmation
        for the exact provider, URL and session.

    This is an internal ingestion-planning response.
    Do not expose session credentials in public API
    responses or logs.
    """

    provider = validate_resolution_request(

        provider,

        session_id,

        max_shared_sources,

        max_session_sources,
    )

    flags = {

        "include_discovery": include_discovery,

        "search_enabled": search_enabled,

        "include_registered": include_registered,

        "include_fallback": include_fallback,

        "include_confirmed": include_confirmed,

        "resolve_dns": resolve_dns,
    }

    for name, value in flags.items():

        if type(value) is not bool:

            raise InvalidSourceRequest(
                f"{name} must be a boolean"
            )

    candidates = []

    errors = []

    # --------------------------------------------------------
    # Stage 1: Registered sources
    # --------------------------------------------------------

    if include_registered:

        candidates.extend(

            get_registered_source_records(
                provider
            )
        )

    # --------------------------------------------------------
    # Stage 2: Curated fallback sources
    # --------------------------------------------------------

    if include_fallback:

        candidates.extend(

            get_fallback_source_records(
                provider
            )
        )

    # --------------------------------------------------------
    # Stage 3: Persistent session confirmations
    # --------------------------------------------------------

    if include_confirmed and session_id:

        candidates.extend(

            get_session_source_records(

                provider,

                session_id,
            )
        )

    # --------------------------------------------------------
    # Stage 4: Optional dynamic discovery
    # --------------------------------------------------------

    if (
        include_discovery
        and discovery_result is None
    ):

        discovery_result = discover_sources(

            provider,

            max_sources=max(

                1,

                max_shared_sources,

                max_session_sources,
            ),

            session_id=session_id,

            search_enabled=search_enabled,
        )

    if discovery_result is not None:

        candidates.extend(

            extract_discovered_source_records(

                provider,

                discovery_result,
            )
        )

        discovery_errors = discovery_result.get(
            "errors",
            [],
        )

        if isinstance(discovery_errors, list):

            errors.extend(

                clean_text(error, 300)

                for error in discovery_errors[:10]
            )

    # --------------------------------------------------------
    # Stage 5: Explicit candidate URLs
    # --------------------------------------------------------

    candidates.extend(

        extract_explicit_source_records(
            discovered_urls
        )
    )

    raw_candidate_count = len(candidates)

    # Bound processing before network validation.

    candidates = sorted(

        candidates,

        key=candidate_priority,

        reverse=True,

    )[:MAX_INPUT_CANDIDATES]

    # --------------------------------------------------------
    # Stage 6: Normalize and deduplicate
    # --------------------------------------------------------

    unique_candidates, excluded = (
        deduplicate_source_records(
            candidates
        )
    )

    shared_sources = []

    session_sources = []

    # --------------------------------------------------------
    # Stage 7: Revalidate every source
    # --------------------------------------------------------

    for candidate in unique_candidates:

        resolved = resolve_source(

            provider,

            candidate,

            session_id,

            resolve_dns=resolve_dns,
        )

        if not resolved.get(
            "eligible_for_research",
            False,
        ):

            excluded.append(resolved)

            continue

        if resolved["storage_scope"] == SCOPE_SHARED:

            shared_sources.append(
                resolved
            )

        elif resolved["storage_scope"] == SCOPE_SESSION:

            if (
                session_id is None
                or resolved["session_id"] != session_id
            ):

                raise SourceAccessDenied(
                    "Session source isolation violation"
                )

            session_sources.append(
                resolved
            )

        else:

            raise SourceResolutionError(
                "Unknown source storage scope"
            )

    # --------------------------------------------------------
    # Stage 8: Apply independent storage limits
    # --------------------------------------------------------

    eligible_shared_count = len(
        shared_sources
    )

    eligible_session_count = len(
        session_sources
    )

    shared_sources = select_sources(

        shared_sources,

        max_shared_sources,
    )

    session_sources = select_sources(

        session_sources,

        max_session_sources,
    )

    eligible_sources = (

        shared_sources

        + session_sources
    )

    unconfirmed_sources = [

        source

        for source in excluded

        if source.get("trust_status") == (
            TRUST_UNCONFIRMED
        )
    ]

    # --------------------------------------------------------
    # Stage 9: Resolution status
    # --------------------------------------------------------

    if eligible_sources:

        status = (
            "partial"
            if errors
            else "success"
        )

    elif (
        eligible_shared_count
        or eligible_session_count
    ):

        status = "no_sources"

    elif unconfirmed_sources:

        status = "source_confirmation_required"

    elif errors:

        status = "failed"

    else:

        status = "no_sources"

    # --------------------------------------------------------
    # Stage 10: Internal ingestion plan
    # --------------------------------------------------------

    return {

        "provider": provider,

        "status": status,

        "shared_sources": shared_sources,

        "session_sources": session_sources,

        "eligible_sources": eligible_sources,

        "excluded_sources": excluded[
            :MAX_EXCLUDED_SOURCES
        ],

        "unconfirmed_candidates": unconfirmed_sources[
            :MAX_EXCLUDED_SOURCES
        ],

        "source_confirmation_required": (

            status == "source_confirmation_required"
        ),

        "has_unconfirmed_candidates": bool(
            unconfirmed_sources
        ),

        "session_scoped": (
            session_id is not None
        ),

        "requires_session_isolation": bool(
            session_sources
        ),

        # Only source-level publication eligibility.
        # Full guide publication requires the existing
        # claim verification and quality checks.

        "official_sources_only": (

            bool(shared_sources)

            and not session_sources
        ),

        "errors": errors,

        "statistics": {

            "raw_candidates": raw_candidate_count,

            "processed_candidates": len(
                candidates
            ),

            "unique_candidates": len(
                unique_candidates
            ),

            "eligible_shared_candidates": (
                eligible_shared_count
            ),

            "eligible_session_candidates": (
                eligible_session_count
            ),

            "selected_shared_sources": len(
                shared_sources
            ),

            "selected_session_sources": len(
                session_sources
            ),

            "total_eligible_sources": len(
                eligible_sources
            ),

            "excluded_sources": len(
                excluded
            ),

            "unconfirmed_sources": len(
                unconfirmed_sources
            ),

            "blocked_sources": sum(

                source.get("trust_status") == (
                    TRUST_BLOCKED
                )

                for source in excluded
            ),

            "rejected_sources": sum(

                source.get("trust_status") == (
                    TRUST_REJECTED
                )

                for source in excluded
            ),

            "dns_validation_requested": resolve_dns,
        },

        "resolved_at": utc_now_iso(),
    }


# ============================================================
# Backward-compatible get_sources()
# ============================================================

def get_sources(
    provider: str,
) -> list[str]:

    """
    Preserve the original Phase 2 interface.

    Returns only curated official documentation URLs.

    This function deliberately never returns
    session-confirmed URLs, because legacy callers
    may write documents into shared storage.

    No DDGS search or LLM inference is performed.
    """

    provider = normalize_provider_name(
        provider
    )

    result = resolve_sources(

        provider,

        include_discovery=False,

        include_confirmed=False,

        resolve_dns=False,

        max_shared_sources=MAX_SHARED_SOURCES,

        max_session_sources=0,
    )

    return [

        source["url"]

        for source in result["shared_sources"]
    ]


def get_official_sources(
    provider: str,
    discovered_urls: Iterable[str | dict] | None = None,
    *,
    discovery_result: dict | None = None,
) -> list[dict]:

    result = resolve_sources(

        provider,

        discovered_urls=discovered_urls,

        discovery_result=discovery_result,

        include_confirmed=False,

        max_shared_sources=MAX_SHARED_SOURCES,

        max_session_sources=0,
    )

    return result["shared_sources"]


def get_session_sources(
    provider: str,
    session_id: str,
) -> list[dict]:

    if session_id is None:

        raise InvalidSourceRequest(
            "Session ID is required"
        )

    result = resolve_sources(

        provider,

        session_id=session_id,

        include_registered=False,

        include_fallback=False,

        include_confirmed=True,

        max_shared_sources=0,

        max_session_sources=MAX_SESSION_SOURCES,
    )

    return result["session_sources"]


# ============================================================
# Ingestion authorization
# ============================================================

def require_authorized_source(
    provider: str,
    url: str,
    session_id: str | None = None,
    *,
    resolve_dns: bool = True,
) -> dict:

    """
    Revalidate authorization immediately before ingestion.

    This does not replace secure HTTP transport,
    redirect checks or DNS-rebinding protections.
    """

    source = resolve_source(

        provider,

        url,

        session_id,

        resolve_dns=resolve_dns,
    )

    if not source.get(
        "eligible_for_research",
        False,
    ):

        raise SourceAccessDenied(

            source.get(

                "reason",

                "Source is not authorized",
            )
        )

    return source


# ============================================================
# Storage metadata
# ============================================================

def get_storage_metadata(
    source: dict,
) -> dict:

    """
    Build internal storage metadata from a resolved source.

    Only call this after fresh source authorization.
    The ingestion and vector-store layers must enforce
    these values independently.
    """

    if not source.get(
        "eligible_for_research",
        False,
    ):

        raise SourceAccessDenied(
            "Cannot store an unauthorized source"
        )

    scope = source.get(
        "storage_scope"
    )

    trust_status = source.get(
        "trust_status"
    )

    session_id = source.get(
        "session_id"
    )

    if scope == SCOPE_SHARED:

        if (
            trust_status != TRUST_OFFICIAL
            or session_id is not None
        ):

            raise SourceAccessDenied(
                "Invalid shared source metadata"
            )

    elif scope == SCOPE_SESSION:

        if (
            trust_status != TRUST_USER_CONFIRMED
            or not session_id
        ):

            raise SourceAccessDenied(
                "Invalid session source metadata"
            )

        validate_session_id(
            session_id
        )

        if is_expired(
            source.get("expires_at")
        ):

            raise SourceAccessDenied(
                "Source approval has expired"
            )

    else:

        raise SourceAccessDenied(
            "Unknown storage scope"
        )

    return {

        "provider": source["provider"],

        "source_url": source["url"],

        "source_trust": trust_status,

        "storage_scope": scope,

        "session_id": session_id,

        "source_origin": source.get(
            "origin",
            "explicit",
        ),

        "source_expires_at": source.get(
            "expires_at"
        ),
    }


# ============================================================
# Shared guide publication source validation
# ============================================================

def is_source_publication_eligible(
    provider: str,
    url: str,
) -> bool:

    """
    Session-confirmed sources cannot support publication
    of a globally shared prebuilt guide.

    This checks source policy only, not factual accuracy
    or complete guide publication eligibility.
    """

    try:

        source = resolve_source(

            provider,

            url,

            session_id=None,

            resolve_dns=False,
        )

    except SourceRegistryError:

        return False

    return (

        source.get("eligible_for_research") is True

        and source.get("trust_status") == TRUST_OFFICIAL

        and source.get("storage_scope") == SCOPE_SHARED

        and source.get("session_id") is None
    )


# ============================================================
# Safe public response serialization
# ============================================================

def serialize_source_resolution(
    result: dict,
) -> dict:

    """
    Remove internal session identifiers before returning
    source-resolution metadata to the frontend.

    This function does not authorize a caller to access
    a resolution result. API session authorization must
    happen before resolution.
    """

    sensitive_fields = {

        "session_id",

        "session_token",

        "session_hash",

        "session_key",
    }

    def sanitize(value):

        if isinstance(value, dict):

            return {

                key: sanitize(item)

                for key, item in value.items()

                if key not in sensitive_fields
            }

        if isinstance(value, list):

            return [

                sanitize(item)

                for item in value
            ]

        return value

    return sanitize(
        deepcopy(result)
    )


# ============================================================
# Configuration health
# ============================================================

def get_source_resolution_health() -> dict:

    return {

        "status": "configured",

        "registered_providers": len(

            list_registered_providers()
        ),

        "configured_provider_sources": len(
            PROVIDER_SOURCES
        ),

        "fallback_providers": len(
            CURATED_FALLBACK_SOURCES
        ),

        "shared_storage_supported": True,

        "session_storage_metadata_supported": True,

        "persistent_confirmation_required": True,

        "independent_trust_validation": True,

        "max_shared_sources": MAX_SHARED_SOURCES,

        "max_session_sources": MAX_SESSION_SOURCES,

        "max_total_sources": MAX_TOTAL_SOURCES,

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
            "APM Integrations unified source resolver"
        )
    )

    parser.add_argument(
        "provider",
        nargs="?",
    )

    parser.add_argument(

        "--discover",

        action="store_true",

        help="Run dynamic documentation discovery",
    )

    parser.add_argument(

        "--offline",

        action="store_true",

        help="Disable external DDGS search",
    )

    parser.add_argument(

        "--urls-only",

        action="store_true",

        help="Return legacy official source URLs",
    )

    parser.add_argument(

        "--validate-dns",

        action="store_true",

        help="Request DNS validation",
    )

    parser.add_argument(

        "--health",

        action="store_true",
    )

    args = parser.parse_args()

    if args.health:

        result = get_source_resolution_health()

    elif not args.provider:

        parser.error(
            "Provider name is required"
        )

    elif args.urls_only:

        result = {

            "provider": normalize_provider_name(
                args.provider
            ),

            "sources": get_sources(
                args.provider
            ),
        }

    else:

        result = resolve_sources(

            args.provider,

            include_discovery=args.discover,

            search_enabled=not args.offline,

            resolve_dns=args.validate_dns,
        )

        result = serialize_source_resolution(
            result
        )

    print(

        json.dumps(

            result,

            indent=2,

            ensure_ascii=False,
        )
    )
