
"""
Dynamic documentation source registry.

Responsibilities:
- Normalize provider identifiers.
- Preserve curated official source policies.
- Validate documentation URLs.
- Store session-scoped source decisions.
- Classify source trust.
- Manage source approval expiration.
- Support dynamic provider research.

User confirmation does not establish independent
provider ownership or official documentation status.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
import secrets
import socket
import sqlite3
import unicodedata

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import (
    urlsplit,
    urlunsplit,
    unquote,
)

from app.config import DATABASE_PATH

from app.guides.registry import (
    resolve_provider_slug,
    get_research_provider_name,
    get_provider_source_urls,
    is_registered_official_url,
)


logger = logging.getLogger(__name__)


# ============================================================
# Configuration
# ============================================================

DEFAULT_APPROVAL_TTL_DAYS = 7

MAX_APPROVAL_TTL_DAYS = 30

MAX_PROVIDER_LENGTH = 100

MAX_URL_LENGTH = 2048

MAX_SOURCES_PER_REQUEST = 10

MAX_SOURCES_PER_SESSION = 100

DATABASE_TIMEOUT_SECONDS = 15


TrustStatus = Literal[
    "official",
    "user_confirmed",
    "unconfirmed",
    "rejected",
    "blocked",
]


# ============================================================
# Exceptions
# ============================================================

class SourceRegistryError(Exception):
    """Base source registry exception."""


class InvalidProviderError(SourceRegistryError):
    """Invalid provider identifier."""


class InvalidSessionError(SourceRegistryError):
    """Invalid source confirmation session."""


class UnsafeSourceError(SourceRegistryError):
    """Unsafe documentation source URL."""


class SourceLimitError(SourceRegistryError):
    """Source confirmation limit exceeded."""


class SourceStorageError(SourceRegistryError):
    """Persistent storage operation failed."""


# ============================================================
# Provider aliases
# ============================================================

DYNAMIC_PROVIDER_ALIASES = {

    "whatsapp business": "whatsapp",

    "whatsapp cloud api": "whatsapp",

    "whatsapp business cloud api": "whatsapp",

    "whatsapp business platform": "whatsapp",

    "instagram graph api": "instagram",

    "instagram business": "instagram",

    "facebook graph api": "facebook",

    "meta graph api": "facebook",

    "telegram bot api": "telegram",

    "telegram bots": "telegram",

    "microsoft team": "microsoft teams",

    "ms teams": "microsoft teams",

    "google calendar api": "google calendar",

    "google sheets api": "google sheets",

    "gmail api": "gmail",
}


# ============================================================
# Additional curated official domains
# ============================================================

# These are explicit developer-maintained policies.
# Search results and LLM outputs must never modify them.

CURATED_OFFICIAL_DOMAINS = {

    "whatsapp": {
        "developers.facebook.com",
        "developers.secure.facebook.com",
        "developers.meta.com",
        "business.whatsapp.com",
        "whatsappbusiness.com",
        "www.whatsappbusiness.com",
    },

    "instagram": {
        "developers.facebook.com",
        "developers.meta.com",
    },

    "facebook": {
        "developers.facebook.com",
        "developers.meta.com",
    },

    "telegram": {
        "core.telegram.org",
    },

    "spotify": {
        "developer.spotify.com",
    },

    "zoom": {
        "developers.zoom.us",
    },

    "microsoft teams": {
        "learn.microsoft.com",
    },

    "google calendar": {
        "developers.google.com",
    },

    "google sheets": {
        "developers.google.com",
    },

    "gmail": {
        "developers.google.com",
    },

    "hubspot": {
        "developers.hubspot.com",
    },

    "shopify": {
        "shopify.dev",
    },

    "salesforce": {
        "developer.salesforce.com",
    },

    "figma": {
        "developers.figma.com",
    },

    "jira": {
        "developer.atlassian.com",
    },

    "trello": {
        "developer.atlassian.com",
    },

    "airtable": {
        "airtable.com",
    },
}


# ============================================================
# Shared documentation platforms
# ============================================================

# A hostname alone cannot establish official ownership
# on platforms hosting third-party documentation.

SHARED_DOCUMENTATION_HOSTS = {

    "github.com",

    "raw.githubusercontent.com",

    "www.postman.com",

    "postman.com",

    "gitlab.com",

    "bitbucket.org",

    "medium.com",

    "www.notion.so",

    "notion.so",
}


# Explicit provider-specific path policies.

CURATED_SHARED_PATHS = {

    "whatsapp": {

        "www.postman.com": (
            "/meta/whatsapp-business-platform/",
        ),

        "postman.com": (
            "/meta/whatsapp-business-platform/",
        ),
    },
}


# Restrict broad documentation domains to relevant
# provider-specific documentation paths.

CURATED_DOMAIN_PATHS = {

    "whatsapp": {

        "developers.facebook.com": (
            "/docs/whatsapp/",
            "/documentation/business-messaging/whatsapp/",
            "/docs/facebook-login/",
            "/docs/app-review/",
        ),

        "developers.secure.facebook.com": (
            "/docs/whatsapp/",
            "/documentation/business-messaging/whatsapp/",
            "/docs/facebook-login/",
            "/docs/app-review/",
        ),

        "developers.meta.com": (
            "/docs/whatsapp/",
            "/documentation/business-messaging/whatsapp/",
        ),
    },

    "instagram": {

        "developers.facebook.com": (
            "/docs/instagram/",
            "/docs/instagram-platform/",
            "/docs/facebook-login/",
            "/docs/app-review/",
        ),

        "developers.meta.com": (
            "/docs/instagram/",
            "/docs/instagram-platform/",
        ),
    },

    "facebook": {

        "developers.facebook.com": (
            "/docs/",
        ),

        "developers.meta.com": (
            "/docs/",
        ),
    },

    "google calendar": {

        "developers.google.com": (
            "/workspace/calendar/",
            "/calendar/",
            "/identity/protocols/oauth2",
        ),
    },

    "google sheets": {

        "developers.google.com": (
            "/workspace/sheets/",
            "/sheets/",
            "/identity/protocols/oauth2",
        ),
    },

    "gmail": {

        "developers.google.com": (
            "/workspace/gmail/",
            "/gmail/",
            "/identity/protocols/oauth2",
        ),
    },

    "microsoft teams": {

        "learn.microsoft.com": (
            "/en-us/microsoftteams/",
            "/en-us/microsoftteams/platform/",
            "/en-us/entra/identity-platform/",
            "/en-us/graph/",
        ),
    },

    "jira": {

        "developer.atlassian.com": (
            "/cloud/jira/",
            "/cloud/jira/platform/",
        ),
    },

    "trello": {

        "developer.atlassian.com": (
            "/cloud/trello/",
        ),
    },
}


# ============================================================
# Date utilities
# ============================================================

def utc_now() -> datetime:

    return datetime.now(timezone.utc)


def utc_now_iso() -> str:

    return utc_now().isoformat()


def parse_datetime(value: str) -> datetime:

    result = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if result.tzinfo is None:

        raise ValueError(
            "Timestamp must include a timezone"
        )

    return result.astimezone(timezone.utc)


# ============================================================
# Provider normalization
# ============================================================

def normalize_provider_name(provider: str) -> str:

    if not isinstance(provider, str):

        raise InvalidProviderError(
            "Provider must be a string"
        )

    provider = unicodedata.normalize(
        "NFKC",
        provider,
    )

    provider = provider.strip().lower()

    provider = re.sub(
        r"[-_]+",
        " ",
        provider,
    )

    provider = " ".join(provider.split())

    if not provider:

        raise InvalidProviderError(
            "Provider name cannot be empty"
        )

    if len(provider) > MAX_PROVIDER_LENGTH:

        raise InvalidProviderError(
            "Provider name is too long"
        )

    if not re.fullmatch(
        r"[\w .+&()]+",
        provider,
        flags=re.UNICODE,
    ):

        raise InvalidProviderError(
            "Provider contains unsupported characters"
        )

    provider = DYNAMIC_PROVIDER_ALIASES.get(
        provider,
        provider,
    )

    # Existing prebuilt registry takes precedence.

    slug = resolve_provider_slug(provider)

    if slug:

        return get_research_provider_name(slug)

    return provider


# ============================================================
# Session management
# ============================================================

def create_session_id() -> str:

    """
    Generate an unpredictable session token.

    The API layer must issue this token to the client
    and treat it as a bearer credential.
    """

    return secrets.token_urlsafe(32)


def validate_session_id(session_id: str) -> str:

    if not isinstance(session_id, str):

        raise InvalidSessionError(
            "Invalid session identifier"
        )

    if not re.fullmatch(
        r"[A-Za-z0-9_-]{32,128}",
        session_id,
    ):

        raise InvalidSessionError(
            "Invalid session identifier"
        )

    return session_id


def hash_session_id(session_id: str) -> str:

    session_id = validate_session_id(session_id)

    return hashlib.sha256(
        session_id.encode("utf-8")
    ).hexdigest()


# ============================================================
# URL normalization
# ============================================================

def normalize_source_url(url: str) -> str:

    if not isinstance(url, str):

        raise UnsafeSourceError(
            "Source URL must be a string"
        )

    url = url.strip()

    if not url or len(url) > MAX_URL_LENGTH:

        raise UnsafeSourceError(
            "Invalid source URL length"
        )

    if any(
        ord(character) < 32
        or ord(character) == 127
        for character in url
    ):

        raise UnsafeSourceError(
            "Control characters in URL"
        )

    if "\\" in url:

        raise UnsafeSourceError(
            "Backslashes in URLs are not allowed"
        )

    if re.search(r"\s", url):

        raise UnsafeSourceError(
            "Whitespace in URLs is not allowed"
        )

    try:

        parsed = urlsplit(url)

        if parsed.scheme.lower() != "https":

            raise UnsafeSourceError(
                "Only HTTPS URLs are allowed"
            )

        if (
            parsed.username is not None
            or parsed.password is not None
        ):

            raise UnsafeSourceError(
                "Credentials in URLs are not allowed"
            )

        if parsed.port not in (None, 443):

            raise UnsafeSourceError(
                "Unsupported network port"
            )

        if not parsed.hostname:

            raise UnsafeSourceError(
                "Missing hostname"
            )

        host = (
            parsed.hostname
            .rstrip(".")
            .encode("idna")
            .decode("ascii")
            .lower()
        )

    except (
        ValueError,
        UnicodeError,
    ) as exc:

        raise UnsafeSourceError(
            "Malformed source URL"
        ) from exc

    if len(host) > 253:

        raise UnsafeSourceError(
            "Hostname is too long"
        )

    # Documentation should use domain names,
    # not raw IPv4 or IPv6 addresses.

    try:

        ipaddress.ip_address(host)

    except ValueError:

        pass

    else:

        raise UnsafeSourceError(
            "IP address URLs are not allowed"
        )

    labels = host.split(".")

    if len(labels) < 2:

        raise UnsafeSourceError(
            "Public domain name required"
        )

    for label in labels:

        if not re.fullmatch(
            r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
            label,
        ):

            raise UnsafeSourceError(
                "Invalid hostname label"
            )

    if labels[-1].isdigit():

        raise UnsafeSourceError(
            "Numeric top-level domains are not allowed"
        )

    blocked_suffixes = (
        ".localhost",
        ".local",
        ".internal",
        ".lan",
        ".home",
        ".test",
        ".invalid",
        ".onion",
    )

    if (
        host == "localhost"
        or host.endswith(blocked_suffixes)
    ):

        raise UnsafeSourceError(
            "Local or private hostname blocked"
        )

    path = parsed.path or "/"

    decoded_path = unquote(path)

    if (
        "\\" in decoded_path
        or ".." in decoded_path.split("/")
        or "." in decoded_path.split("/")
        or "%" in decoded_path
        or any(
            ord(character) < 32
            or ord(character) == 127
            for character in decoded_path
        )
    ):

        raise UnsafeSourceError(
            "Unsafe or ambiguous URL path"
        )

    # Reject URL-encoded path separators to prevent
    # ambiguity in shared-hosting path policies.

    if re.search(
        r"%2f|%5c",
        path,
        flags=re.IGNORECASE,
    ):

        raise UnsafeSourceError(
            "Encoded path separators are not allowed"
        )

    # Fragments are not sent to the HTTP server.
    # Query strings are preserved because they can
    # identify different documentation resources.

    normalized = urlunsplit((
        "https",
        host,
        path,
        parsed.query,
        "",
    ))

    return normalized


# ============================================================
# DNS and public network validation
# ============================================================

def validate_public_hostname(hostname: str) -> list[str]:

    try:

        addresses = socket.getaddrinfo(
            hostname,
            443,
            type=socket.SOCK_STREAM,
        )

    except socket.gaierror as exc:

        raise UnsafeSourceError(
            f"DNS resolution failed: {hostname}"
        ) from exc

    if not addresses:

        raise UnsafeSourceError(
            "No network addresses found"
        )

    resolved_ips = set()

    for address in addresses:

        raw_ip = address[4][0]

        try:

            ip = ipaddress.ip_address(raw_ip)

        except ValueError as exc:

            raise UnsafeSourceError(
                "Invalid resolved IP address"
            ) from exc

        if isinstance(
            ip,
            ipaddress.IPv6Address,
        ):

            if ip.ipv4_mapped:

                ip = ip.ipv4_mapped

        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_unspecified
        ):

            raise UnsafeSourceError(
                "Non-public network address blocked"
            )

        resolved_ips.add(str(ip))

    return sorted(resolved_ips)


def validate_source_url(
    url: str,
    *,
    resolve_dns: bool = True,
) -> dict:

    normalized_url = normalize_source_url(url)

    parsed = urlsplit(normalized_url)

    hostname = parsed.hostname

    addresses = []

    if resolve_dns:

        addresses = validate_public_hostname(
            hostname
        )

    return {

        "url": normalized_url,

        "hostname": hostname,

        "path": parsed.path,

        "resolved_ips": addresses,
    }


# ============================================================
# Official documentation policies
# ============================================================

def path_matches(
    path: str,
    prefix: str,
) -> bool:

    path = unquote(path)

    if prefix.endswith("/"):

        return (
            path == prefix.rstrip("/")
            or path.startswith(prefix)
        )

    return (
        path == prefix
        or path.startswith(prefix + "/")
    )


def is_curated_official_source(
    provider: str,
    url: str,
) -> bool:

    provider = normalize_provider_name(
        provider
    )

    try:

        normalized_url = normalize_source_url(
            url
        )

    except UnsafeSourceError:

        return False

    parsed = urlsplit(normalized_url)

    hostname = parsed.hostname

    path = parsed.path

    slug = resolve_provider_slug(provider)

    # Exact URLs from the existing registry are
    # preserved, including curated shared platforms.

    if slug:

        for registered_url in (
            get_provider_source_urls(slug)
        ):

            try:

                if (
                    normalize_source_url(
                        registered_url
                    )
                    == normalized_url
                ):

                    return True

            except UnsafeSourceError:

                continue

    # Shared platforms require explicit path policy.

    if hostname in SHARED_DOCUMENTATION_HOSTS:

        prefixes = (
            CURATED_SHARED_PATHS
            .get(provider, {})
            .get(hostname, ())
        )

        return any(

            path_matches(path, prefix)

            for prefix in prefixes
        )

    # Preserve existing official domain policy.

    if slug and is_registered_official_url(
        slug,
        normalized_url,
    ):

        return True

    approved_domains = (
        CURATED_OFFICIAL_DOMAINS.get(
            provider,
            set(),
        )
    )

    if hostname not in approved_domains:

        return False

    prefixes = (
        CURATED_DOMAIN_PATHS
        .get(provider, {})
        .get(hostname)
    )

    if prefixes is not None:

        return any(

            path_matches(path, prefix)

            for prefix in prefixes
        )

    return True


# ============================================================
# SQLite connection management
# ============================================================

@contextmanager
def registry_connection():

    DATABASE_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    connection = None

    try:

        connection = sqlite3.connect(

            str(DATABASE_PATH),

            timeout=DATABASE_TIMEOUT_SECONDS,
        )

        connection.row_factory = sqlite3.Row

        connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        connection.execute(
            "PRAGMA busy_timeout = 15000"
        )

        yield connection

        connection.commit()

    except sqlite3.Error as exc:

        if connection is not None:

            connection.rollback()

        logger.exception(
            "Source registry database operation failed"
        )

        raise SourceStorageError(
            "Source registry storage operation failed"
        ) from exc

    except Exception:

        if connection is not None:

            connection.rollback()

        raise

    finally:

        if connection is not None:

            connection.close()


# ============================================================
# Database initialization
# ============================================================

def initialize_domain_registry() -> None:

    with registry_connection() as connection:

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS
            approved_sources (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                provider TEXT NOT NULL,

                source_url TEXT NOT NULL,

                hostname TEXT NOT NULL,

                session_hash TEXT NOT NULL,

                trust_status TEXT NOT NULL
                    CHECK (
                        trust_status IN (
                            'user_confirmed',
                            'rejected'
                        )
                    ),

                title TEXT,

                created_at TEXT NOT NULL,

                confirmed_at TEXT NOT NULL,

                expires_at TEXT NOT NULL,

                last_fetched_at TEXT,

                active INTEGER NOT NULL DEFAULT 1
                    CHECK (active IN (0, 1)),

                UNIQUE (
                    provider,
                    source_url,
                    session_hash
                )
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS
            idx_approved_sources_provider_session

            ON approved_sources (
                provider,
                session_hash,
                active
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS
            idx_approved_sources_expiry

            ON approved_sources (
                expires_at
            )
            """
        )


# ============================================================
# Serialization
# ============================================================

def serialize_source(row: sqlite3.Row) -> dict:

    result = dict(row)

    # Never expose the session hash in API responses.

    result.pop("session_hash", None)

    result["active"] = bool(
        result["active"]
    )

    result["expired"] = (
        parse_datetime(
            result["expires_at"]
        ) <= utc_now()
    )

    return result


# ============================================================
# Read source decisions
# ============================================================

def get_source_decision(
    provider: str,
    url: str,
    session_id: str,
) -> dict | None:

    provider = normalize_provider_name(
        provider
    )

    url = normalize_source_url(url)

    session_hash = hash_session_id(
        session_id
    )

    initialize_domain_registry()

    with registry_connection() as connection:

        row = connection.execute(
            """
            SELECT *

            FROM approved_sources

            WHERE provider = ?

              AND source_url = ?

              AND session_hash = ?

              AND active = 1
            """,

            (
                provider,
                url,
                session_hash,
            ),

        ).fetchone()

    if row is None:

        return None

    result = serialize_source(row)

    if result["expired"]:

        return None

    return result


# ============================================================
# Source trust classification
# ============================================================

def classify_source(
    provider: str,
    url: str,
    session_id: str | None = None,
    *,
    resolve_dns: bool = False,
) -> dict:

    provider = normalize_provider_name(
        provider
    )

    try:

        validated = validate_source_url(

            url,

            resolve_dns=resolve_dns,
        )

    except UnsafeSourceError as exc:

        return {

            "provider": provider,

            "url": url,

            "trust_status": "blocked",

            "eligible_for_research": False,

            "official": False,

            "reason": str(exc),
        }

    normalized_url = validated["url"]

    decision = None

    if session_id is not None:

        decision = get_source_decision(

            provider,

            normalized_url,

            session_id,
        )

    # A user may reject even a curated source
    # for their own research session.

    if (
        decision
        and decision["trust_status"] == "rejected"
    ):

        return {

            "provider": provider,

            "url": normalized_url,

            "hostname": validated["hostname"],

            "trust_status": "rejected",

            "eligible_for_research": False,

            "official": False,

            "reason": "Rejected in this session",
        }

    if is_curated_official_source(
        provider,
        normalized_url,
    ):

        return {

            "provider": provider,

            "url": normalized_url,

            "hostname": validated["hostname"],

            "trust_status": "official",

            "eligible_for_research": True,

            "official": True,

            "reason": (
                "Matches curated official source policy"
            ),
        }

    if (
        decision
        and decision["trust_status"]
        == "user_confirmed"
    ):

        return {

            "provider": provider,

            "url": normalized_url,

            "hostname": validated["hostname"],

            "trust_status": "user_confirmed",

            "eligible_for_research": True,

            "official": False,

            "expires_at": decision["expires_at"],

            "reason": (
                "Explicitly confirmed in this session"
            ),
        }

    return {

        "provider": provider,

        "url": normalized_url,

        "hostname": validated["hostname"],

        "trust_status": "unconfirmed",

        "eligible_for_research": False,

        "official": False,

        "reason": (
            "Provider ownership has not been established"
        ),
    }


# ============================================================
# Write source decisions
# ============================================================

def record_source_decision(
    provider: str,
    url: str,
    session_id: str,
    *,
    decision: Literal[
        "user_confirmed",
        "rejected",
    ],
    title: str | None = None,
    ttl_days: int = DEFAULT_APPROVAL_TTL_DAYS,
    require_active_session: bool = False,
) -> dict:

    provider = normalize_provider_name(
        provider
    )

    session_hash = hash_session_id(
        session_id
    )

    if decision not in {
        "user_confirmed",
        "rejected",
    }:

        raise SourceRegistryError(
            "Unsupported source decision"
        )

    if (
        type(ttl_days) is not int
        or not 1 <= ttl_days <= MAX_APPROVAL_TTL_DAYS
    ):

        raise SourceRegistryError(
            "Invalid approval expiration period"
        )

    validated = validate_source_url(

        url,

        resolve_dns=(
            decision == "user_confirmed"
        ),
    )

    normalized_url = validated["url"]

    hostname = validated["hostname"]

    if title is not None:

        title = str(title).strip()[:300]

    now = utc_now()

    expires_at = now + timedelta(
        days=ttl_days
    )

    initialize_domain_registry()

    with registry_connection() as connection:

        # Serialize the count and insert operation.

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        # Check inside the write transaction so revocation during DNS cannot
        # recreate a session's source approvals.
        if require_active_session:
            active_session = connection.execute(
                """
                SELECT 1 FROM research_sessions
                WHERE session_hash = ? AND active = 1
                  AND revoked_at IS NULL AND expires_at > ?
                """,
                (session_hash, utc_now().isoformat()),
            ).fetchone()
            if active_session is None:
                raise SourceRegistryError("Research session is no longer active")


        existing = connection.execute(
            """
            SELECT id

            FROM approved_sources

            WHERE provider = ?

              AND source_url = ?

              AND session_hash = ?
            """,

            (
                provider,
                normalized_url,
                session_hash,
            ),

        ).fetchone()

        if existing is None:

            count = connection.execute(
                """
                SELECT COUNT(*)

                FROM approved_sources

                WHERE session_hash = ?
                """,

                (session_hash,),

            ).fetchone()[0]

            if count >= MAX_SOURCES_PER_SESSION:

                raise SourceLimitError(
                    "Session source limit exceeded"
                )

        connection.execute(
            """
            INSERT INTO approved_sources (

                provider,

                source_url,

                hostname,

                session_hash,

                trust_status,

                title,

                created_at,

                confirmed_at,

                expires_at,

                active

            )

            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)

            ON CONFLICT (
                provider,
                source_url,
                session_hash
            )

            DO UPDATE SET

                hostname = excluded.hostname,

                trust_status = excluded.trust_status,

                title = excluded.title,

                confirmed_at = excluded.confirmed_at,

                expires_at = excluded.expires_at,

                active = 1
            """,

            (
                provider,
                normalized_url,
                hostname,
                session_hash,
                decision,
                title,
                now.isoformat(),
                now.isoformat(),
                expires_at.isoformat(),
            ),
        )

        row = connection.execute(
            """
            SELECT *

            FROM approved_sources

            WHERE provider = ?

              AND source_url = ?

              AND session_hash = ?
            """,

            (
                provider,
                normalized_url,
                session_hash,
            ),

        ).fetchone()

    logger.info(

        "Source decision recorded: %s | %s | %s",

        provider,

        hostname,

        decision,
    )

    return serialize_source(row)


# ============================================================
# Confirm and reject sources
# ============================================================

def confirm_source(
    provider: str,
    url: str,
    session_id: str,
    *,
    title: str | None = None,
    ttl_days: int = DEFAULT_APPROVAL_TTL_DAYS,
    require_active_session: bool = False,
) -> dict:

    return record_source_decision(

        provider,

        url,

        session_id,

        decision="user_confirmed",

        title=title,

        ttl_days=ttl_days,
        require_active_session=require_active_session,
    )


def reject_source(
    provider: str,
    url: str,
    session_id: str,
    *,
    title: str | None = None,
    ttl_days: int = DEFAULT_APPROVAL_TTL_DAYS,
    require_active_session: bool = False,
) -> dict:

    return record_source_decision(

        provider,

        url,

        session_id,

        decision="rejected",

        title=title,

        ttl_days=ttl_days,
        require_active_session=require_active_session,
    )


# ============================================================
# Batch source confirmation
# ============================================================

def confirm_sources(
    provider: str,
    urls: list[str],
    session_id: str,
    *,
    ttl_days: int = DEFAULT_APPROVAL_TTL_DAYS,
    require_active_session: bool = False,
) -> dict:

    provider = normalize_provider_name(
        provider
    )

    validate_session_id(session_id)

    if not isinstance(urls, list):

        raise SourceRegistryError(
            "Sources must be provided as a list"
        )

    if not urls:

        raise SourceRegistryError(
            "At least one source is required"
        )

    if len(urls) > MAX_SOURCES_PER_REQUEST:

        raise SourceLimitError(
            "Too many sources in one request"
        )

    confirmed = []

    failed = []

    seen = set()

    for url in urls:

        try:

            normalized = normalize_source_url(
                url
            )

            if normalized in seen:

                continue

            seen.add(normalized)

            result = confirm_source(

                provider,

                normalized,

                session_id,

                ttl_days=ttl_days,
                require_active_session=require_active_session,
            )

            confirmed.append(result)

        except SourceRegistryError as exc:

            failed.append({

                "url": str(url),

                "error": str(exc),
            })

    if confirmed and failed:

        status = "partial"

    elif confirmed:

        status = "success"

    else:

        status = "failed"

    return {

        "provider": provider,

        "status": status,

        "confirmed_count": len(confirmed),

        "failed_count": len(failed),

        "confirmed_sources": confirmed,

        "failed_sources": failed,
    }


# ============================================================
# List session sources
# ============================================================

def list_session_sources(
    provider: str,
    session_id: str,
    *,
    include_rejected: bool = False,
    include_expired: bool = False,
) -> list[dict]:

    provider = normalize_provider_name(
        provider
    )

    session_hash = hash_session_id(
        session_id
    )

    initialize_domain_registry()

    with registry_connection() as connection:

        rows = connection.execute(
            """
            SELECT *

            FROM approved_sources

            WHERE provider = ?

              AND session_hash = ?

              AND active = 1

            ORDER BY confirmed_at DESC
            """,

            (
                provider,
                session_hash,
            ),

        ).fetchall()

    results = []

    for row in rows:

        source = serialize_source(row)

        if (
            source["expired"]
            and not include_expired
        ):

            continue

        if (
            source["trust_status"] == "rejected"
            and not include_rejected
        ):

            continue

        results.append(source)

    return results


def get_confirmed_source_urls(
    provider: str,
    session_id: str,
) -> list[str]:

    return [

        source["source_url"]

        for source in list_session_sources(

            provider,

            session_id,
        )

        if source["trust_status"]
        == "user_confirmed"
    ]


# ============================================================
# Combine curated and dynamic sources
# ============================================================

def get_approved_source_urls(
    provider: str,
    session_id: str | None = None,
) -> list[str]:

    provider = normalize_provider_name(
        provider
    )

    sources = []

    slug = resolve_provider_slug(provider)

    if slug:

        sources.extend(
            get_provider_source_urls(slug)
        )

    if session_id is not None:

        sources.extend(

            get_confirmed_source_urls(

                provider,

                session_id,
            )
        )

    results = []

    seen = set()

    for url in sources:

        classification = classify_source(

            provider,

            url,

            session_id,
        )

        if not classification[
            "eligible_for_research"
        ]:

            continue

        normalized = classification["url"]

        if normalized in seen:

            continue

        seen.add(normalized)

        results.append(normalized)

    return results


# ============================================================
# Fetch authorization
# ============================================================

def authorize_source_fetch(
    provider: str,
    url: str,
    session_id: str | None = None,
) -> dict:

    """
    Validate source trust and DNS immediately
    before an HTTP request.

    The scraper must call this again for every
    redirect destination.
    """

    result = classify_source(

        provider,

        url,

        session_id,

        resolve_dns=True,
    )

    if not result["eligible_for_research"]:

        raise UnsafeSourceError(
            result["reason"]
        )

    return result


# ============================================================
# Source revocation
# ============================================================

def revoke_source(
    provider: str,
    url: str,
    session_id: str,
) -> bool:

    provider = normalize_provider_name(
        provider
    )

    normalized_url = normalize_source_url(
        url
    )

    session_hash = hash_session_id(
        session_id
    )

    initialize_domain_registry()

    with registry_connection() as connection:

        cursor = connection.execute(
            """
            UPDATE approved_sources

            SET active = 0

            WHERE provider = ?

              AND source_url = ?

              AND session_hash = ?

              AND active = 1
            """,

            (
                provider,
                normalized_url,
                session_hash,
            ),
        )

        changed = cursor.rowcount > 0

    return changed


# ============================================================
# Source fetch tracking
# ============================================================

def mark_source_fetched(
    provider: str,
    url: str,
    session_id: str,
) -> bool:

    provider = normalize_provider_name(
        provider
    )

    normalized_url = normalize_source_url(
        url
    )

    session_hash = hash_session_id(
        session_id
    )

    initialize_domain_registry()

    now = utc_now_iso()

    with registry_connection() as connection:

        cursor = connection.execute(
            """
            UPDATE approved_sources

            SET last_fetched_at = ?

            WHERE provider = ?

              AND source_url = ?

              AND session_hash = ?

              AND active = 1

              AND trust_status = 'user_confirmed'

              AND expires_at > ?
            """,

            (
                now,
                provider,
                normalized_url,
                session_hash,
                now,
            ),
        )

        changed = cursor.rowcount > 0

    return changed


# ============================================================
# Expired source cleanup
# ============================================================

def cleanup_expired_sources() -> dict:

    initialize_domain_registry()

    now = utc_now_iso()

    with registry_connection() as connection:

        cursor = connection.execute(
            """
            DELETE FROM approved_sources

            WHERE expires_at <= ?
            """,

            (now,),
        )

        deleted = cursor.rowcount

    return {

        "deleted_sources": deleted,

        "cleaned_at": now,
    }


# ============================================================
# Session statistics
# ============================================================

def get_session_statistics(
    session_id: str,
) -> dict:

    session_hash = hash_session_id(
        session_id
    )

    initialize_domain_registry()

    with registry_connection() as connection:

        rows = connection.execute(
            """
            SELECT *

            FROM approved_sources

            WHERE session_hash = ?
            """,

            (session_hash,),

        ).fetchall()

    sources = [

        serialize_source(row)

        for row in rows
    ]

    active_sources = [

        source

        for source in sources

        if source["active"]

        and not source["expired"]
    ]

    return {

        "total_records": len(sources),

        "active_confirmed_sources": sum(

            source["trust_status"]
            == "user_confirmed"

            for source in active_sources
        ),

        "active_rejected_sources": sum(

            source["trust_status"]
            == "rejected"

            for source in active_sources
        ),

        "expired_sources": sum(

            source["expired"]

            for source in sources
        ),

        "revoked_sources": sum(

            not source["active"]

            for source in sources
        ),

        "providers": sorted({

            source["provider"]

            for source in active_sources
        }),

        "maximum_session_sources":
            MAX_SOURCES_PER_SESSION,

        "checked_at": utc_now_iso(),
    }


# ============================================================
# Registry health
# ============================================================

def check_domain_registry_health() -> dict:

    initialize_domain_registry()

    with registry_connection() as connection:

        connection.execute(
            "SELECT 1"
        ).fetchone()

    return {

        "status": "healthy",

        "storage": "sqlite",

        "table": "approved_sources",

        "default_approval_ttl_days":
            DEFAULT_APPROVAL_TTL_DAYS,

        "curated_dynamic_providers":
            len(CURATED_OFFICIAL_DOMAINS),

        "maximum_sources_per_request":
            MAX_SOURCES_PER_REQUEST,

        "maximum_sources_per_session":
            MAX_SOURCES_PER_SESSION,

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
            "APM Integrations dynamic source registry"
        )
    )

    parser.add_argument(

        "command",

        choices=[
            "init",
            "health",
            "classify",
            "cleanup",
        ],
    )

    parser.add_argument(
        "--provider"
    )

    parser.add_argument(
        "--url"
    )

    args = parser.parse_args()

    if args.command == "init":

        initialize_domain_registry()

        result = {

            "status": "initialized",

            "table": "approved_sources",
        }

    elif args.command == "health":

        result = check_domain_registry_health()

    elif args.command == "cleanup":

        result = cleanup_expired_sources()

    elif args.command == "classify":

        if not args.provider or not args.url:

            parser.error(
                "classify requires --provider and --url"
            )

        result = classify_source(

            args.provider,

            args.url,
        )

    print(json.dumps(

        result,

        indent=2,

        ensure_ascii=False,
    ))
