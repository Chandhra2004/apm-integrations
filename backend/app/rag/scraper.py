
"""
APM Integrations secure documentation scraper.

Phase 5B:
- Official and session-confirmed source authorization.
- HTTPS-only requests.
- Public IP validation.
- IP-pinned connections against DNS rebinding.
- TLS certificate and hostname verification.
- Independent redirect authorization.
- Bounded response sizes and retry handling.
- HTML, Markdown and plain-text extraction.
- Source trust and storage metadata preservation.
- Backward compatibility with legacy ingestion.

No paid services or additional packages required.
"""

from __future__ import annotations

import http.client
import ipaddress
import logging
import re
import socket
import ssl
import time

from datetime import datetime, timezone
from email.message import Message
from typing import Iterable
from urllib.parse import (
    urlsplit,
    urljoin,
)

from bs4 import BeautifulSoup

from app.rag.domain_registry import (
    normalize_provider_name,
    normalize_source_url,
    UnsafeSourceError,
)
from app.rag.redaction import redact_provider_tokens

from app.rag.sources import (
    require_authorized_source,
    get_storage_metadata,
    SourceAccessDenied,
    PROVIDER_SOURCES,
)


logger = logging.getLogger(__name__)


# ============================================================
# Configuration
# ============================================================

MAX_BYTES = 2 * 1024 * 1024

MAX_TEXT_LENGTH = 500_000

MIN_CONTENT_LENGTH = 200

MAX_URL_LENGTH = 2048

MAX_REDIRECTS = 4

MAX_RETRIES = 2

MAX_DNS_ADDRESSES = 16

CONNECT_TIMEOUT = 10

READ_TIMEOUT = 15

TOTAL_TIMEOUT = 90

READ_CHUNK_SIZE = 16_384

RETRY_DELAY_SECONDS = 1


USER_AGENT = (
    "APM-Integrations-Research/0.5"
)


HTML_CONTENT_TYPES = {

    "text/html",

    "application/xhtml+xml",
}


TEXT_CONTENT_TYPES = {

    "text/plain",

    "text/markdown",

    "text/x-markdown",
}


SUPPORTED_CONTENT_TYPES = (

    HTML_CONTENT_TYPES

    | TEXT_CONTENT_TYPES
)


REDIRECT_STATUS_CODES = {

    301,

    302,

    303,

    307,

    308,
}


RETRYABLE_STATUS_CODES = {

    408,

    429,

    500,

    502,

    503,

    504,
}


BLOCKED_HOSTNAMES = {

    "localhost",

    "localhost.localdomain",

    "metadata",

    "metadata.google.internal",

    "instance-data",

    "host.docker.internal",

    "gateway.docker.internal",
}


BLOCKED_HOST_SUFFIXES = (

    ".localhost",

    ".local",

    ".internal",

    ".lan",

    ".home",

    ".onion",
)


BLOCKED_NETWORKS = tuple(

    ipaddress.ip_network(network)

    for network in [

        "0.0.0.0/8",

        "10.0.0.0/8",

        "100.64.0.0/10",

        "127.0.0.0/8",

        "169.254.0.0/16",

        "172.16.0.0/12",

        "192.0.0.0/24",

        "192.168.0.0/16",

        "198.18.0.0/15",

        "224.0.0.0/4",

        "240.0.0.0/4",

        "::/128",

        "::1/128",

        "::ffff:0:0/96",

        "64:ff9b::/96",

        "64:ff9b:1::/48",

        "100::/64",

        "2001::/32",

        "2002::/16",

        "fc00::/7",

        "fe80::/10",

        "ff00::/8",
    ]
)


# ============================================================
# Exceptions
# ============================================================

class ScraperError(Exception):
    """Base documentation scraper exception."""


class ScraperSecurityError(ScraperError):
    """Security validation failure."""


class ScraperAuthorizationError(
    ScraperSecurityError
):
    """Source authorization failure."""


class ScraperNetworkError(ScraperError):
    """Network or connection failure."""


class ScraperTimeoutError(
    ScraperNetworkError
):
    """Request deadline exceeded."""


class ScraperHTTPError(ScraperError):

    def __init__(
        self,
        status_code: int,
    ):

        self.status_code = status_code

        super().__init__(
            f"HTTP request failed: {status_code}"
        )


class RetryableHTTPError(
    ScraperHTTPError
):

    def __init__(
        self,
        status_code: int,
        retry_after: float | None = None,
    ):

        self.retry_after = retry_after

        super().__init__(
            status_code
        )


class ScraperContentError(ScraperError):
    """Unsupported or invalid document content."""


class ScraperSizeError(
    ScraperContentError
):
    """Document exceeds configured size limits."""


# ============================================================
# Time utilities
# ============================================================

def utc_now_iso() -> str:

    return datetime.now(
        timezone.utc
    ).isoformat()


def remaining_time(
    deadline: float,
) -> float:

    remaining = (
        deadline - time.monotonic()
    )

    if remaining <= 0:

        raise ScraperTimeoutError(
            "Documentation request deadline exceeded"
        )

    return remaining


# ============================================================
# IP address validation
# ============================================================

def is_public_ip(
    address: str,
) -> bool:

    try:

        ip = ipaddress.ip_address(
            address
        )

    except ValueError:

        return False

    if not ip.is_global:

        return False

    if (

        ip.is_private

        or ip.is_loopback

        or ip.is_link_local

        or ip.is_multicast

        or ip.is_reserved

        or ip.is_unspecified
    ):

        return False

    if isinstance(
        ip,
        ipaddress.IPv6Address,
    ):

        if ip.ipv4_mapped is not None:

            return False

        if ip.scope_id is not None:

            return False

    for network in BLOCKED_NETWORKS:

        if (

            ip.version == network.version

            and ip in network
        ):

            return False

    return True


# ============================================================
# Hostname validation
# ============================================================

def validate_hostname(
    hostname: str,
) -> str:

    if not hostname:

        raise ScraperSecurityError(
            "Missing hostname"
        )

    hostname = (
        hostname.lower().rstrip(".")
    )

    if hostname in BLOCKED_HOSTNAMES:

        raise ScraperSecurityError(
            "Blocked hostname"
        )

    if hostname.endswith(
        BLOCKED_HOST_SUFFIXES
    ):

        raise ScraperSecurityError(
            "Internal hostname is not allowed"
        )

    # Reject literal IP URLs.
    #
    # Documentation sources should use
    # provider-controlled HTTPS hostnames.

    try:

        ipaddress.ip_address(
            hostname
        )

    except ValueError:

        pass

    else:

        raise ScraperSecurityError(
            "Literal IP URLs are not allowed"
        )

    if "." not in hostname:

        raise ScraperSecurityError(
            "Fully qualified hostname required"
        )

    if len(hostname) > 253:

        raise ScraperSecurityError(
            "Hostname is too long"
        )

    labels = hostname.split(".")

    for label in labels:

        if not re.fullmatch(

            r"[a-z0-9]"
            r"(?:[a-z0-9-]{0,61}[a-z0-9])?",

            label,
        ):

            raise ScraperSecurityError(
                "Invalid hostname label"
            )

    return hostname


# ============================================================
# URL validation
# ============================================================

def validate_url(
    url: str,
    allowed_hosts: Iterable[str] | None = None,
) -> str:

    """
    Validate URL syntax and optional legacy host policy.

    This does not authorize the source or
    establish a network connection.
    """

    if not isinstance(
        url,
        str,
    ):

        raise ScraperSecurityError(
            "URL must be a string"
        )

    if len(url) > MAX_URL_LENGTH:

        raise ScraperSecurityError(
            "URL exceeds maximum length"
        )

    if any(

        ord(character) < 32

        or ord(character) == 127

        for character in url
    ):

        raise ScraperSecurityError(
            "URL contains control characters"
        )

    if "\\" in url:

        raise ScraperSecurityError(
            "Backslashes are not allowed in URLs"
        )

    try:

        normalized_url = normalize_source_url(
            url
        )

        parsed = urlsplit(
            normalized_url
        )

        port = parsed.port

    except (
        UnsafeSourceError,
        ValueError,
    ) as exc:

        raise ScraperSecurityError(
            "Invalid or unsafe URL"
        ) from exc

    if parsed.scheme != "https":

        raise ScraperSecurityError(
            "Only HTTPS URLs are allowed"
        )

    if (

        parsed.username is not None

        or parsed.password is not None
    ):

        raise ScraperSecurityError(
            "URL credentials are not allowed"
        )

    if port not in (
        None,
        443,
    ):

        raise ScraperSecurityError(
            "Only HTTPS port 443 is allowed"
        )

    hostname = validate_hostname(
        parsed.hostname or ""
    )

    if allowed_hosts is not None:

        if isinstance(
            allowed_hosts,
            str,
        ):

            allowed_hosts = [
                allowed_hosts
            ]

        normalized_hosts = {

            str(host).lower().rstrip(".")

            for host in allowed_hosts
        }

        if hostname not in normalized_hosts:

            raise ScraperSecurityError(
                "Hostname is outside the allowed policy"
            )

    return normalized_url


# ============================================================
# DNS resolution
# ============================================================

def resolve_public_addresses(
    hostname: str,
) -> list[str]:

    """
    Resolve once and validate every returned address.

    If any returned address is unsafe,
    reject the entire hostname.
    """

    hostname = validate_hostname(
        hostname
    )

    try:

        results = socket.getaddrinfo(

            hostname,

            443,

            family=socket.AF_UNSPEC,

            type=socket.SOCK_STREAM,

            proto=socket.IPPROTO_TCP,
        )

    except OSError as exc:

        raise ScraperNetworkError(
            "DNS resolution failed"
        ) from exc

    addresses = []

    for result in results:

        address = result[4][0]

        if not is_public_ip(
            address
        ):

            raise ScraperSecurityError(
                "DNS returned a non-public address"
            )

        if address not in addresses:

            addresses.append(
                address
            )

    if not addresses:

        raise ScraperNetworkError(
            "No usable DNS addresses found"
        )

    if len(addresses) > MAX_DNS_ADDRESSES:

        raise ScraperSecurityError(
            "Too many DNS addresses returned"
        )

    return addresses


# ============================================================
# TLS configuration
# ============================================================

def create_tls_context() -> ssl.SSLContext:

    context = ssl.create_default_context()

    context.check_hostname = True

    context.verify_mode = ssl.CERT_REQUIRED

    context.minimum_version = (
        ssl.TLSVersion.TLSv1_2
    )

    return context


# ============================================================
# IP-pinned HTTPS transport
# ============================================================

class PinnedHTTPSConnection(
    http.client.HTTPSConnection
):

    """
    Connect directly to an already validated IP.

    The original hostname is retained for:

    - HTTP Host header
    - TLS Server Name Indication
    - TLS certificate hostname verification

    No second hostname DNS lookup is performed.
    """

    def __init__(
        self,
        hostname: str,
        pinned_ip: str,
        timeout: float,
        context: ssl.SSLContext,
    ):

        if not is_public_ip(
            pinned_ip
        ):

            raise ScraperSecurityError(
                "Unsafe pinned IP address"
            )

        if (

            not context.check_hostname

            or context.verify_mode
            != ssl.CERT_REQUIRED
        ):

            raise ScraperSecurityError(
                "TLS verification must remain enabled"
            )

        self.pinned_ip = str(

            ipaddress.ip_address(
                pinned_ip
            )
        )

        self.tls_context = context

        super().__init__(

            host=hostname,

            port=443,

            timeout=timeout,

            context=context,
        )

    def connect(self):

        ip = ipaddress.ip_address(
            self.pinned_ip
        )

        if ip.version == 4:

            family = socket.AF_INET

            target = (
                self.pinned_ip,
                443,
            )

        else:

            family = socket.AF_INET6

            target = (
                self.pinned_ip,
                443,
                0,
                0,
            )

        raw_socket = socket.socket(

            family,

            socket.SOCK_STREAM,
        )

        try:

            raw_socket.settimeout(
                self.timeout
            )

            # Direct numeric IP connection.
            #
            # Do not replace this with a
            # hostname-based connection.

            raw_socket.connect(
                target
            )

            peer_ip = str(

                ipaddress.ip_address(

                    raw_socket.getpeername()[0]
                )
            )

            if peer_ip != self.pinned_ip:

                raise ScraperSecurityError(
                    "Connected IP differs from pinned IP"
                )

            if not is_public_ip(
                peer_ip
            ):

                raise ScraperSecurityError(
                    "Connected peer is not public"
                )

            # Preserve the original hostname
            # for TLS SNI and certificate validation.

            self.sock = (
                self.tls_context.wrap_socket(

                    raw_socket,

                    server_hostname=self.host,
                )
            )

        except BaseException:

            raw_socket.close()

            raise


# ============================================================
# Legacy provider resolution
# ============================================================

def infer_provider_from_url(
    url: str,
) -> str:

    """
    Legacy compatibility for scrape_document(url).

    Only exact configured documentation URLs
    can infer a provider automatically.

    Dynamic URLs must explicitly supply provider.
    """

    normalized_url = validate_url(
        url
    )

    matches = set()

    for provider, urls in (
        PROVIDER_SOURCES.items()
    ):

        for configured_url in urls:

            try:

                candidate = normalize_source_url(
                    configured_url
                )

            except UnsafeSourceError:

                continue

            if candidate == normalized_url:

                matches.add(

                    normalize_provider_name(
                        provider
                    )
                )

    if len(matches) != 1:

        raise ScraperAuthorizationError(
            "Explicit provider is required for "
            "dynamic or ambiguous documentation URLs"
        )

    return next(
        iter(matches)
    )


# ============================================================
# Source authorization
# ============================================================

def authorize_source(
    provider: str,
    url: str,
    session_id: str | None = None,
    allowed_hosts: Iterable[str] | None = None,
) -> dict:

    url = validate_url(

        url,

        allowed_hosts,
    )

    try:

        source = require_authorized_source(

            provider,

            url,

            session_id,

            # DNS is resolved separately by the
            # pinned transport immediately before
            # establishing the connection.

            resolve_dns=False,
        )

    except SourceAccessDenied as exc:

        raise ScraperAuthorizationError(
            "Documentation source is not authorized"
        ) from exc

    if source.get(
        "eligible_for_research"
    ) is not True:

        raise ScraperAuthorizationError(
            "Source is not eligible for research"
        )

    return source


# ============================================================
# Redirect authorization
# ============================================================

def authorize_redirect(
    provider: str,
    current_source: dict,
    redirect_url: str,
    session_id: str | None = None,
    allowed_hosts: Iterable[str] | None = None,
) -> dict:

    """
    Every redirect destination requires authorization.

    A session-confirmed source does not grant
    permission to arbitrary URLs on the same domain.

    Redirects cannot silently change storage scope.
    """

    target_source = authorize_source(

        provider,

        redirect_url,

        session_id,

        allowed_hosts,
    )

    if (

        current_source["storage_scope"]

        != target_source["storage_scope"]
    ):

        raise ScraperAuthorizationError(
            "Redirect cannot change storage scope"
        )

    if (

        current_source["trust_status"]

        != target_source["trust_status"]
    ):

        raise ScraperAuthorizationError(
            "Redirect cannot change source trust"
        )

    if target_source["storage_scope"] == "session":

        if (

            target_source.get("session_id")

            != current_source.get("session_id")
        ):

            raise ScraperAuthorizationError(
                "Redirect violates session isolation"
            )

    return target_source


# ============================================================
# HTTP request helpers
# ============================================================

def build_request_target(
    url: str,
) -> str:

    parsed = urlsplit(
        url
    )

    target = parsed.path or "/"

    if parsed.query:

        target += (
            "?" + parsed.query
        )

    if not target.startswith("/"):

        raise ScraperSecurityError(
            "Invalid HTTP request target"
        )

    if target.startswith("//"):

        raise ScraperSecurityError(
            "Ambiguous HTTP request target"
        )

    try:

        target.encode("ascii")

    except UnicodeEncodeError as exc:

        raise ScraperSecurityError(
            "URL path must be percent-encoded"
        ) from exc

    return target


def build_request_headers(
    hostname: str,
) -> dict[str, str]:

    return {

        "Host": hostname,

        "User-Agent": USER_AGENT,

        "Accept": (

            "text/html,"
            "application/xhtml+xml,"
            "text/markdown,"
            "text/plain;q=0.9"
        ),

        # Avoid compressed response expansion.

        "Accept-Encoding": "identity",

        "Connection": "close",
    }


def parse_retry_after(
    value: str | None,
) -> float | None:

    if not value:

        return None

    try:

        seconds = float(
            value
        )

    except ValueError:

        return None

    if not 0 <= seconds <= 10:

        return None

    return seconds


# ============================================================
# Content header validation
# ============================================================

def parse_content_type(
    value: str,
) -> tuple[str, str]:

    if not value:

        raise ScraperContentError(
            "Missing Content-Type header"
        )

    message = Message()

    message["Content-Type"] = value

    content_type = (
        message.get_content_type().lower()
    )

    charset = (
        message.get_content_charset()
        or "utf-8"
    )

    if content_type not in (
        SUPPORTED_CONTENT_TYPES
    ):

        raise ScraperContentError(
            f"Unsupported content type: {content_type}"
        )

    return (
        content_type,
        charset,
    )


def validate_response_headers(
    response: http.client.HTTPResponse,
) -> tuple[str, str]:

    content_type, charset = (
        parse_content_type(

            response.getheader(
                "Content-Type",
                "",
            )
        )
    )

    content_encoding = (

        response.getheader(
            "Content-Encoding",
            "identity",
        )

        .strip()

        .lower()
    )

    if content_encoding not in {

        "",

        "identity",
    }:

        raise ScraperContentError(
            "Compressed responses are not accepted"
        )

    disposition = (

        response.getheader(
            "Content-Disposition",
            "",
        )

        .lower()
    )

    if "attachment" in disposition:

        raise ScraperContentError(
            "Download attachments are not supported"
        )

    content_length = response.getheader(
        "Content-Length"
    )

    if content_length is not None:

        try:

            declared_size = int(
                content_length
            )

        except ValueError as exc:

            raise ScraperContentError(
                "Invalid Content-Length header"
            ) from exc

        if declared_size < 0:

            raise ScraperContentError(
                "Invalid negative response size"
            )

        if declared_size > MAX_BYTES:

            raise ScraperSizeError(
                "Declared response size exceeds limit"
            )

    return (
        content_type,
        charset,
    )


# ============================================================
# Bounded response reading
# ============================================================

def read_response_body(
    response: http.client.HTTPResponse,
    deadline: float,
) -> bytes:

    content = bytearray()

    while True:

        remaining_time(
            deadline
        )

        # Read at most one byte beyond the limit
        # so oversized responses are rejected.

        remaining_bytes = (
            MAX_BYTES - len(content) + 1
        )

        read_size = min(

            READ_CHUNK_SIZE,

            remaining_bytes,
        )

        chunk = response.read1(
            read_size
        )

        if not chunk:

            break

        content.extend(
            chunk
        )

        if len(content) > MAX_BYTES:

            raise ScraperSizeError(
                "Response body exceeds size limit"
            )

    if not content:

        raise ScraperContentError(
            "Empty documentation response"
        )

    return bytes(
        content
    )


# ============================================================
# Single pinned HTTPS request
# ============================================================

def request_pinned_url(
    url: str,
    pinned_ip: str,
    deadline: float,
    *,
    prefer_html: bool = False,
) -> dict:

    parsed = urlsplit(
        url
    )

    hostname = validate_hostname(
        parsed.hostname or ""
    )

    connection = PinnedHTTPSConnection(

        hostname=hostname,

        pinned_ip=pinned_ip,

        timeout=min(

            CONNECT_TIMEOUT,

            remaining_time(
                deadline
            ),
        ),

        context=create_tls_context(),
    )

    response = None

    try:

        connection.connect()

        connection.sock.settimeout(

            min(

                READ_TIMEOUT,

                remaining_time(
                    deadline
                ),
            )
        )

        headers = build_request_headers(hostname)
        if prefer_html:
            headers["Accept"] = "text/html,application/xhtml+xml"

        connection.request(

            method="GET",

            url=build_request_target(
                url
            ),

            headers=headers,
        )

        response = connection.getresponse()

        status = response.status

        if status in REDIRECT_STATUS_CODES:

            location = response.getheader(
                "Location"
            )

            if not location:

                raise ScraperHTTPError(
                    status
                )

            return {

                "status": status,

                "redirect": location,
            }

        if status in RETRYABLE_STATUS_CODES:

            raise RetryableHTTPError(

                status,

                parse_retry_after(

                    response.getheader(
                        "Retry-After"
                    )
                ),
            )

        if status != 200:

            raise ScraperHTTPError(
                status
            )

        content_type, charset = (
            validate_response_headers(
                response
            )
        )

        body = read_response_body(

            response,

            deadline,
        )

        return {

            "status": status,

            "content_type": content_type,

            "charset": charset,

            "body": body,

            "bytes_downloaded": len(body),
        }

    except ssl.SSLCertVerificationError as exc:

        raise ScraperSecurityError(
            "TLS certificate verification failed"
        ) from exc

    except ssl.SSLError as exc:

        raise ScraperSecurityError(
            "TLS connection validation failed"
        ) from exc

    except (
        socket.timeout,
        TimeoutError,
    ) as exc:

        raise ScraperTimeoutError(
            "Documentation connection timed out"
        ) from exc

    except (
        OSError,
        http.client.HTTPException,
    ) as exc:

        raise ScraperNetworkError(
            "HTTPS documentation request failed"
        ) from exc

    finally:

        if response is not None:

            response.close()

        connection.close()


# ============================================================
# Retry handling
# ============================================================

def request_with_retries(
    provider: str,
    source: dict,
    deadline: float,
    session_id: str | None = None,
    allowed_hosts: Iterable[str] | None = None,
    *,
    prefer_html: bool = False,
) -> dict:

    """
    Retry transient failures only.

    Security failures, invalid content,
    unauthorized sources and permanent HTTP
    errors are not retried.
    """

    last_error = None

    for attempt in range(
        MAX_RETRIES + 1
    ):

        remaining_time(
            deadline
        )

        # Revalidate authorization on every attempt.

        current_source = authorize_source(

            provider,

            source["url"],

            session_id,

            allowed_hosts,
        )

        if (

            current_source["storage_scope"]

            != source["storage_scope"]
        ):

            raise ScraperAuthorizationError(
                "Source authorization changed"
            )

        retry_after = None

        try:

            hostname = urlsplit(

                current_source["url"]

            ).hostname

            addresses = resolve_public_addresses(
                hostname
            )

            remaining_time(
                deadline
            )

            # Rotate validated addresses
            # across retry attempts.

            pinned_ip = addresses[

                attempt % len(addresses)
            ]

            return request_pinned_url(

                current_source["url"],

                pinned_ip,

                deadline,

                prefer_html=prefer_html,
            )

        except RetryableHTTPError as exc:

            last_error = exc

            retry_after = exc.retry_after

        except ScraperNetworkError as exc:

            last_error = exc

        if attempt >= MAX_RETRIES:

            break

        delay = (

            retry_after

            if retry_after is not None

            else RETRY_DELAY_SECONDS
            * (2 ** attempt)
        )

        if delay >= remaining_time(
            deadline
        ):

            raise ScraperTimeoutError(
                "Retry exceeds request deadline"
            )

        logger.warning(

            "Documentation request retry "
            "provider=%s attempt=%s error=%s",

            provider,

            attempt + 1,

            type(last_error).__name__,
        )

        time.sleep(
            delay
        )

    if last_error is not None:

        raise last_error

    raise ScraperNetworkError(
        "Documentation request failed"
    )


# ============================================================
# Text normalization
# ============================================================

def normalize_document_text(
    text: str,
) -> str:

    text = (

        text.replace("\u00a0", " ")

        .replace("\u202f", " ")

        .replace("\u200b", "")

        .replace("\ufeff", "")

        .replace("\r\n", "\n")

        .replace("\r", "\n")
    )

    text = re.sub(

        r"[^\S\n]+",

        " ",

        text,
    )

    text = re.sub(

        r"\n[ \t]+",

        "\n",

        text,
    )

    text = re.sub(

        r"\n{3,}",

        "\n\n",

        text,
    )

    return text.strip()


# ============================================================
# Document content validation
# ============================================================

BLOCKED_PAGE_TITLES = {

    "access denied",

    "forbidden",

    "just a moment",

    "attention required",

    "page not found",

    "404",

    "404 not found",

    "sign in",

    "log in",

    "login",

    "service unavailable",
}


BLOCKED_PAGE_INDICATORS = (

    "verify you are human",

    "checking your browser before accessing",

    "enable javascript and cookies to continue",

    "complete the security check",

    "request blocked",

    "you have been blocked",

    "captcha verification",

    "please verify that you are not a robot",
)


def validate_document_content(
    title: str,
    text: str,
) -> None:

    if not text:

        raise ScraperContentError(
            "Document contains no usable text"
        )

    if len(text) < MIN_CONTENT_LENGTH:

        raise ScraperContentError(
            "Document contains insufficient text"
        )

    if len(text) > MAX_TEXT_LENGTH:

        raise ScraperSizeError(
            "Extracted text exceeds maximum length"
        )

    if "\x00" in text:

        raise ScraperContentError(
            "Binary content detected"
        )

    normalized_title = (

        title.lower().strip()

        .rstrip("!.")
    )

    if normalized_title in BLOCKED_PAGE_TITLES:

        raise ScraperContentError(
            "Access restriction or error page detected"
        )

    beginning = text[:1500].lower()

    if any(

        indicator in beginning

        for indicator in BLOCKED_PAGE_INDICATORS
    ):

        raise ScraperContentError(
            "Anti-bot challenge detected"
        )


# ============================================================
# HTML extraction
# ============================================================

def extract_html_document(
    url: str,
    content: bytes | str,
    charset: str = "utf-8",
) -> dict:

    if isinstance(
        content,
        bytes,
    ):

        soup = BeautifulSoup(

            content,

            "html.parser",

            from_encoding=charset,
        )

    else:

        soup = BeautifulSoup(

            content,

            "html.parser",
        )

    title = ""

    if soup.title:

        title = soup.title.get_text(

            " ",

            strip=True,
        )

    if not title:

        heading = soup.find("h1")

        if heading:

            title = heading.get_text(

                " ",

                strip=True,
            )

    if not title:

        title = url

    # Remove non-document elements.

    for element in soup.select(

        "script, style, nav, footer, "
        "header, aside, noscript, iframe, "
        "svg, template, button, form"
    ):

        element.decompose()

    # Prefer the documentation content container.

    container = (

        soup.find("main")

        or soup.find("article")

        or soup.find(
            attrs={"role": "main"}
        )

        or soup.body

        or soup
    )

    # Preserve paragraph boundaries while
    # keeping inline OAuth scopes, endpoints
    # and identifiers readable.

    for element in container.find_all(

        [

            "p",

            "div",

            "section",

            "h1",

            "h2",

            "h3",

            "h4",

            "h5",

            "h6",

            "li",

            "pre",

            "tr",

            "blockquote",
        ]
    ):

        element.insert_before("\n")

        element.append("\n")

    for element in container.find_all(
        "br"
    ):

        element.replace_with("\n")

    text = container.get_text(

        separator=" ",

        strip=False,
    )

    # Some otherwise valid HTML articles include a few stray NUL characters.
    # Keep a replacement character so adjacent OAuth identifiers stay distinct.
    null_count = text.count("\x00")
    if container.name in {"main", "article"} and 0 < null_count * 1000 <= len(text):
        text = text.replace("\x00", "\ufffd")

    text = normalize_document_text(
        text
    )

    title = normalize_document_text(
        title
    )[:300]

    validate_document_content(

        title,

        text,
    )

    return {

        "url": url,

        "title": title,

        "text": text,
    }


# ============================================================
# Markdown and plain-text extraction
# ============================================================

def decode_text_content(
    content: bytes,
    charset: str,
) -> str:

    try:

        return content.decode(

            charset,

            errors="strict",
        )

    except (
        UnicodeDecodeError,
        LookupError,
    ):

        try:

            return content.decode(

                "utf-8-sig",

                errors="strict",
            )

        except UnicodeDecodeError as exc:

            raise ScraperContentError(
                "Unable to decode documentation text"
            ) from exc


def extract_text_document(
    url: str,
    content: bytes,
    charset: str = "utf-8",
) -> dict:

    text = decode_text_content(

        content,

        charset,
    )

    text = normalize_document_text(
        text
    )

    beginning = text[:500].lower()

    # Some documentation servers return
    # HTML using a plain-text MIME type.

    if (

        beginning.startswith("<!doctype html")

        or beginning.startswith("<html")
    ):

        return extract_html_document(

            url,

            text,
        )

    # JSON API responses are not treated
    # as documentation in this scraper.

    if text.startswith(
        ("{", "[")
    ):

        raise ScraperContentError(
            "Structured API response is not supported"
        )

    title = url

    heading = re.search(

        r"^#\s+(.+)$",

        text,

        flags=re.MULTILINE,
    )

    if heading:

        title = heading.group(1)

    else:

        first_line = text.splitlines()[0] if text else ""

        if 0 < len(first_line) <= 150:

            title = first_line

    title = normalize_document_text(
        title
    )[:300]

    validate_document_content(

        title,

        text,
    )

    return {

        "url": url,

        "title": title,

        "text": text,
    }


# ============================================================
# Document extraction dispatcher
# ============================================================

def extract_document(
    url: str,
    response: dict,
) -> dict:

    content_type = response[
        "content_type"
    ]

    content = response[
        "body"
    ]

    charset = response.get(

        "charset",

        "utf-8",
    )

    if content_type in HTML_CONTENT_TYPES:
        document = extract_html_document(url, content, charset)
    elif content_type in TEXT_CONTENT_TYPES:
        document = extract_text_document(url, content, charset)
    else:
        raise ScraperContentError("Unsupported document format")

    document["title"] = redact_provider_tokens(document["title"])
    document["text"] = redact_provider_tokens(document["text"])
    return document


# ============================================================
# Main secure scraper
# ============================================================

def scrape_document(
    url: str,
    allowed_hosts: Iterable[str] | None = None,
    *,
    provider: str | None = None,
    session_id: str | None = None,
    prefer_html: bool = False,
) -> dict:

    """
    Securely fetch and extract documentation.

    Legacy usage:

        scrape_document(
            url,
            allowed_hosts=allowed_hosts,
        )

    Recommended official source usage:

        scrape_document(
            url,
            provider="slack",
        )

    Session-confirmed source usage:

        scrape_document(
            url,
            provider="unknownapp",
            session_id=session_id,
        )

    Returns original fields:

        url
        title
        text

    Additional fields preserve trust,
    storage scope and retrieval metadata.
    """

    deadline = (

        time.monotonic()

        + TOTAL_TIMEOUT
    )

    if allowed_hosts is not None:

        if isinstance(
            allowed_hosts,
            str,
        ):

            allowed_hosts = (
                allowed_hosts,
            )

        else:

            allowed_hosts = tuple(
                allowed_hosts
            )

    url = validate_url(

        url,

        allowed_hosts,
    )

    if provider is None:

        if session_id is not None:

            raise ScraperAuthorizationError(
                "Explicit provider required "
                "for session research"
            )

        provider = infer_provider_from_url(
            url
        )

    provider = normalize_provider_name(
        provider
    )

    initial_source = authorize_source(

        provider,

        url,

        session_id,

        allowed_hosts,
    )

    current_source = initial_source

    requested_url = initial_source[
        "url"
    ]

    visited = set()

    redirect_chain = []

    for redirect_count in range(
        MAX_REDIRECTS + 1
    ):

        remaining_time(
            deadline
        )

        current_url = current_source[
            "url"
        ]

        if current_url in visited:

            raise ScraperSecurityError(
                "Redirect loop detected"
            )

        visited.add(
            current_url
        )

        response = request_with_retries(

            provider,

            current_source,

            deadline,

            session_id,

            allowed_hosts,

            prefer_html=prefer_html,
        )

        # ----------------------------------------------------
        # Redirect processing
        # ----------------------------------------------------

        if response["status"] in (
            REDIRECT_STATUS_CODES
        ):

            if redirect_count >= MAX_REDIRECTS:

                raise ScraperSecurityError(
                    "Maximum redirect count exceeded"
                )

            location = response[
                "redirect"
            ]

            if any(

                ord(character) < 32

                or ord(character) == 127

                for character in location
            ):

                raise ScraperSecurityError(
                    "Invalid redirect Location header"
                )

            redirect_url = urljoin(

                current_url,

                location,
            )

            next_source = authorize_redirect(

                provider,

                current_source,

                redirect_url,

                session_id,

                allowed_hosts,
            )

            redirect_chain.append({

                "from": current_url,

                "to": next_source["url"],

                "status": response["status"],
            })

            current_source = next_source

            continue

        # ----------------------------------------------------
        # Document extraction
        # ----------------------------------------------------

        document = extract_document(

            current_url,

            response,
        )

        remaining_time(
            deadline
        )

        # ----------------------------------------------------
        # Final authorization revalidation
        # ----------------------------------------------------

        # Check both the originally approved URL
        # and the final document URL.

        fresh_initial_source = authorize_source(

            provider,

            requested_url,

            session_id,

            allowed_hosts,
        )

        fresh_final_source = authorize_source(

            provider,

            current_url,

            session_id,

            allowed_hosts,
        )

        if (

            fresh_initial_source["storage_scope"]

            != initial_source["storage_scope"]

            or fresh_final_source["storage_scope"]

            != initial_source["storage_scope"]
        ):

            raise ScraperAuthorizationError(
                "Source authorization changed during fetch"
            )

        storage_metadata = get_storage_metadata(
            fresh_final_source
        )

        document.update({

            "provider": provider,

            "requested_url": requested_url,

            "final_url": current_url,

            "source_url": current_url,

            "content_type": response[
                "content_type"
            ],

            "http_status": response[
                "status"
            ],

            "bytes_downloaded": response[
                "bytes_downloaded"
            ],

            "text_length": len(
                document["text"]
            ),

            "retrieved_at": utc_now_iso(),

            "redirect_count": len(
                redirect_chain
            ),

            "redirect_chain": redirect_chain,

            "trust_status": fresh_final_source[
                "trust_status"
            ],

            "official": fresh_final_source[
                "official"
            ],

            "storage_metadata": storage_metadata,

            "publication_eligible": (

                fresh_final_source[
                    "publication_eligible"
                ]

                and initial_source[
                    "publication_eligible"
                ]
            ),
        })

        logger.info(

            "Documentation fetched "
            "provider=%s hostname=%s "
            "trust=%s bytes=%s text_length=%s",

            provider,

            urlsplit(
                current_url
            ).hostname,

            document["trust_status"],

            document["bytes_downloaded"],

            document["text_length"],
        )

        return document

    raise ScraperSecurityError(
        "Redirect processing failed"
    )


# ============================================================
# Structured source record compatibility
# ============================================================

def scrape_source(
    source: dict,
    session_id: str | None = None,
) -> dict:

    """
    Fetch a structured source returned by sources.py.

    Caller-supplied trust fields are not used
    as authorization.

    The authenticated session must be passed
    independently by the trusted caller.
    """

    if not isinstance(
        source,
        dict,
    ):

        raise ScraperAuthorizationError(
            "Invalid source record"
        )

    provider = source.get(
        "provider"
    )

    url = source.get(
        "url"
    )

    if not isinstance(
        provider,
        str,
    ):

        raise ScraperAuthorizationError(
            "Source provider is required"
        )

    if not isinstance(
        url,
        str,
    ):

        raise ScraperAuthorizationError(
            "Source URL is required"
        )

    return scrape_document(

        url,

        provider=provider,

        session_id=session_id,
    )


# ============================================================
# Public document metadata
# ============================================================

def get_document_metadata(
    document: dict,
) -> dict:

    """
    Return non-secret diagnostic metadata.

    Does not include session credentials
    or complete documentation content.
    """

    return {

        "provider": document.get(
            "provider"
        ),

        "url": document.get(
            "url"
        ),

        "title": document.get(
            "title"
        ),

        "content_type": document.get(
            "content_type"
        ),

        "http_status": document.get(
            "http_status"
        ),

        "bytes_downloaded": document.get(
            "bytes_downloaded"
        ),

        "text_length": document.get(
            "text_length"
        ),

        "trust_status": document.get(
            "trust_status"
        ),

        "storage_scope": document.get(

            "storage_metadata",

            {},

        ).get(
            "storage_scope"
        ),

        "redirect_count": document.get(
            "redirect_count"
        ),

        "retrieved_at": document.get(
            "retrieved_at"
        ),

        "publication_eligible": document.get(
            "publication_eligible"
        ),
    }


# ============================================================
# Scraper configuration health
# ============================================================

def get_scraper_health() -> dict:

    return {

        "status": "configured",

        "transport": "IP-pinned HTTPS",

        "https_only": True,

        "tls_verification": True,

        "minimum_tls_version": "1.2",

        "dns_address_validation": True,

        "redirect_reauthorization": True,

        "session_authorization": True,

        "automatic_proxy_usage": False,

        "cookies_enabled": False,

        "max_response_bytes": MAX_BYTES,

        "max_text_length": MAX_TEXT_LENGTH,

        "max_redirects": MAX_REDIRECTS,

        "max_retries": MAX_RETRIES,

        "connect_timeout_seconds": CONNECT_TIMEOUT,

        "read_timeout_seconds": READ_TIMEOUT,

        "request_deadline_seconds": TOTAL_TIMEOUT,

        "supported_content_types": sorted(

            SUPPORTED_CONTENT_TYPES
        ),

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
            "APM Integrations secure "
            "documentation scraper"
        )
    )

    parser.add_argument(

        "provider",

        nargs="?",
    )

    parser.add_argument(

        "url",

        nargs="?",
    )

    parser.add_argument(

        "--health",

        action="store_true",
    )

    parser.add_argument(

        "--preview",

        action="store_true",
    )

    args = parser.parse_args()

    if args.health:

        result = get_scraper_health()

    elif not args.provider or not args.url:

        parser.error(
            "Provider and URL are required"
        )

    else:

        try:

            document = scrape_document(

                args.url,

                provider=args.provider,
            )

            result = get_document_metadata(
                document
            )

            result["status"] = "success"

            if args.preview:

                result["preview"] = (
                    document["text"][:1500]
                )

        except ScraperError as exc:

            result = {

                "status": "failed",

                "error_type": type(exc).__name__,

                "error": str(exc),
            }

            print(

                json.dumps(

                    result,

                    indent=2,
                )
            )

            raise SystemExit(1)

    print(

        json.dumps(

            result,

            indent=2,

            ensure_ascii=False,
        )
    )
