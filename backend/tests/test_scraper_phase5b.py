
import http.client
import socket
import ssl
import time

from unittest.mock import (
    Mock,
    patch,
)

import pytest

from app.rag.scraper import (
    MAX_BYTES,
    ScraperSecurityError,
    ScraperAuthorizationError,
    ScraperContentError,
    ScraperSizeError,
    ScraperHTTPError,
    ScraperNetworkError,
    RetryableHTTPError,
    PinnedHTTPSConnection,
    is_public_ip,
    validate_url,
    resolve_public_addresses,
    create_tls_context,
    authorize_source,
    authorize_redirect,
    extract_document,
    extract_html_document,
    extract_text_document,
    parse_content_type,
    validate_response_headers,
    read_response_body,
    request_with_retries,
    scrape_document,
    infer_provider_from_url,
)


SLACK_URL = (
    "https://docs.slack.dev/"
    "authentication/installing-with-oauth/"
)

UNKNOWN_URL = (
    "https://example.com/docs/oauth"
)


DOCUMENT_TEXT = (

    "OAuth integration documentation. "

    "Create an application in the developer "

    "console and configure a redirect URI. "

    "Request appropriate application permissions "

    "and exchange the authorization code "

    "for an access token. "
) * 5


def official_source(
    url=SLACK_URL,
):

    return {

        "provider": "slack",

        "url": url,

        "eligible_for_research": True,

        "trust_status": "official",

        "official": True,

        "storage_scope": "shared",

        "session_id": None,

        "publication_eligible": True,

        "expires_at": None,
    }


@pytest.mark.parametrize(

    "address",

    [

        "127.0.0.1",

        "10.0.0.1",

        "192.168.1.1",

        "172.16.0.1",

        "169.254.169.254",

        "100.64.0.1",

        "0.0.0.0",

        "::1",

        "fc00::1",

        "fe80::1",

        "::ffff:127.0.0.1",

        "224.0.0.1",

        "64:ff9b::a00:1",
    ],
)
def test_non_public_ip_blocked(
    address,
):

    assert not is_public_ip(
        address
    )


@pytest.mark.parametrize(

    "address",

    [

        "8.8.8.8",

        "1.1.1.1",

        "2606:4700:4700::1111",
    ],
)
def test_public_ip_allowed(
    address,
):

    assert is_public_ip(
        address
    )


@pytest.mark.parametrize(

    "url",

    [

        "http://example.com/docs",

        "https://localhost/admin",

        "https://127.0.0.1/admin",

        "https://169.254.169.254/",

        "https://metadata.google.internal/",

        "https://example.com:8080/docs",

        "https://user:password@example.com/",

        "file:///etc/passwd",
    ],
)
def test_unsafe_urls(
    url,
):

    with pytest.raises(
        ScraperSecurityError
    ):

        validate_url(url)


def test_legacy_host_policy():

    with pytest.raises(
        ScraperSecurityError
    ):

        validate_url(

            UNKNOWN_URL,

            allowed_hosts=[
                "docs.slack.dev"
            ],
        )


def test_mixed_dns_addresses_rejected():

    fake_dns = [

        (

            socket.AF_INET,

            socket.SOCK_STREAM,

            socket.IPPROTO_TCP,

            "",

            ("8.8.8.8", 443),
        ),

        (

            socket.AF_INET,

            socket.SOCK_STREAM,

            socket.IPPROTO_TCP,

            "",

            ("127.0.0.1", 443),
        ),
    ]

    with patch(

        "app.rag.scraper.socket.getaddrinfo",

        return_value=fake_dns,
    ):

        with pytest.raises(
            ScraperSecurityError
        ):

            resolve_public_addresses(
                "example.com"
            )


def test_dns_public_address():

    fake_dns = [

        (

            socket.AF_INET,

            socket.SOCK_STREAM,

            socket.IPPROTO_TCP,

            "",

            ("8.8.8.8", 443),
        )
    ]

    with patch(

        "app.rag.scraper.socket.getaddrinfo",

        return_value=fake_dns,
    ):

        assert resolve_public_addresses(

            "example.com"

        ) == ["8.8.8.8"]


def test_tls_verification_enabled():

    context = create_tls_context()

    assert context.check_hostname

    assert context.verify_mode == (
        ssl.CERT_REQUIRED
    )

    assert context.minimum_version >= (
        ssl.TLSVersion.TLSv1_2
    )


def test_pinned_connection_uses_numeric_ip():

    raw_socket = Mock()

    raw_socket.getpeername.return_value = (

        "8.8.8.8",

        443,
    )

    context = Mock()

    context.check_hostname = True

    context.verify_mode = ssl.CERT_REQUIRED

    context.wrap_socket.return_value = Mock()

    connection = PinnedHTTPSConnection(

        hostname="example.com",

        pinned_ip="8.8.8.8",

        timeout=10,

        context=context,
    )

    with patch(

        "app.rag.scraper.socket.socket",

        return_value=raw_socket,
    ):

        with patch(

            "app.rag.scraper.socket.getaddrinfo",

            side_effect=AssertionError(
                "Unexpected second DNS lookup"
            ),
        ):

            connection.connect()

    raw_socket.connect.assert_called_once_with(

        ("8.8.8.8", 443)
    )

    context.wrap_socket.assert_called_once_with(

        raw_socket,

        server_hostname="example.com",
    )

    connection.close()


def test_pinned_connection_peer_mismatch():

    raw_socket = Mock()

    raw_socket.getpeername.return_value = (

        "1.1.1.1",

        443,
    )

    connection = PinnedHTTPSConnection(

        hostname="example.com",

        pinned_ip="8.8.8.8",

        timeout=10,

        context=create_tls_context(),
    )

    with patch(

        "app.rag.scraper.socket.socket",

        return_value=raw_socket,
    ):

        with pytest.raises(
            ScraperSecurityError
        ):

            connection.connect()


def test_unconfirmed_source_rejected():

    with pytest.raises(
        ScraperAuthorizationError
    ):

        authorize_source(

            "testapp",

            UNKNOWN_URL,
        )


def test_official_redirect():

    target = (

        "https://docs.slack.dev/"
        "authentication/using-pkce/"
    )

    source = authorize_redirect(

        "slack",

        official_source(),

        target,
    )

    assert source["storage_scope"] == "shared"


def test_unconfirmed_redirect_rejected():

    with pytest.raises(
        ScraperAuthorizationError
    ):

        authorize_redirect(

            "slack",

            official_source(),

            UNKNOWN_URL,
        )


def test_private_redirect_rejected():

    with pytest.raises(
        ScraperSecurityError
    ):

        authorize_redirect(

            "slack",

            official_source(),

            "https://127.0.0.1/admin",
        )


def test_redirect_scope_change_rejected():

    target = official_source(
        UNKNOWN_URL
    )

    target.update({

        "storage_scope": "session",

        "trust_status": "user_confirmed",

        "session_id": "synthetic-session",

        "official": False,
    })

    with patch(

        "app.rag.scraper.authorize_source",

        return_value=target,
    ):

        with pytest.raises(
            ScraperAuthorizationError
        ):

            authorize_redirect(

                "slack",

                official_source(),

                UNKNOWN_URL,
            )


def test_html_extraction():

    html = f"""
    <html>
        <head>
            <title>OAuth Documentation</title>
        </head>
        <body>
            <nav>REMOVE NAVIGATION</nav>
            <main>
                <h1>OAuth Guide</h1>
                <p>{DOCUMENT_TEXT}</p>
                <script>REMOVE SCRIPT</script>
            </main>
            <footer>REMOVE FOOTER</footer>
        </body>
    </html>
    """

    document = extract_html_document(

        SLACK_URL,

        html,
    )

    assert document["title"] == (
        "OAuth Documentation"
    )

    assert "authorization code" in (
        document["text"]
    )

    assert "REMOVE NAVIGATION" not in (
        document["text"]
    )

    assert "REMOVE SCRIPT" not in (
        document["text"]
    )

    assert "REMOVE FOOTER" not in (
        document["text"]
    )


def test_markdown_extraction():

    content = (

        "# OAuth Guide\n\n"

        + DOCUMENT_TEXT
    ).encode("utf-8")

    document = extract_text_document(

        UNKNOWN_URL,

        content,
    )

    assert document["title"] == (
        "OAuth Guide"
    )

    assert "access token" in (
        document["text"]
    )


def test_html_article_tolerates_sparse_nuls_without_accepting_binary_text():
    html = f"<article><h1>OAuth Guide</h1><p>{DOCUMENT_TEXT * 15}scope\x00value</p></article>"
    document = extract_html_document(UNKNOWN_URL, html)
    assert "scope\ufffdvalue" in document["text"]

    dense_nuls = f"<article>{DOCUMENT_TEXT}{'character\x00' * 100}</article>"
    with pytest.raises(ScraperContentError, match="Binary content"):
        extract_html_document(UNKNOWN_URL, dense_nuls)


def test_insufficient_content():

    with pytest.raises(
        ScraperContentError
    ):

        extract_text_document(

            UNKNOWN_URL,

            b"Short text",
        )


def test_document_extraction_redacts_provider_token_examples():
    slack_example = "xoxb-" + "123-" * 4 + "example"
    dropbox_example = "sl." + "A" * 40
    content = f"# OAuth Guide {slack_example}\n\n{DOCUMENT_TEXT}\n\n{dropbox_example}"
    document = extract_document(UNKNOWN_URL, {
        "content_type": "text/markdown",
        "body": content.encode("utf-8"),
        "charset": "utf-8",
    })
    assert slack_example not in document["title"]
    assert slack_example not in document["text"]
    assert dropbox_example not in document["text"]
    assert "[REDACTED_TOKEN]" in document["text"]
    assert "access token" in document["text"]


def test_antibot_page_rejected():

    html = (

        "<html><head>"

        "<title>Just a moment</title>"

        "</head><body>"

        "Verify you are human. " * 30

        + "</body></html>"
    )

    with pytest.raises(
        ScraperContentError
    ):

        extract_html_document(

            UNKNOWN_URL,

            html,
        )


@pytest.mark.parametrize(

    "content_type",

    [

        "application/json",

        "application/pdf",

        "image/png",

        "application/octet-stream",
    ],
)
def test_unsupported_content_types(
    content_type,
):

    with pytest.raises(
        ScraperContentError
    ):

        parse_content_type(
            content_type
        )


def test_markdown_content_type():

    mime, charset = parse_content_type(

        "text/markdown; charset=utf-8"
    )

    assert mime == "text/markdown"

    assert charset == "utf-8"


def test_declared_size_limit():

    response = Mock()

    headers = {

        "Content-Type": "text/html",

        "Content-Length": str(
            MAX_BYTES + 1
        ),
    }

    response.getheader.side_effect = (

        lambda key, default=None:

        headers.get(key, default)
    )

    with pytest.raises(
        ScraperSizeError
    ):

        validate_response_headers(
            response
        )


def test_compressed_response_rejected():

    response = Mock()

    headers = {

        "Content-Type": "text/html",

        "Content-Encoding": "gzip",
    }

    response.getheader.side_effect = (

        lambda key, default=None:

        headers.get(key, default)
    )

    with pytest.raises(
        ScraperContentError
    ):

        validate_response_headers(
            response
        )


def test_streamed_size_limit():

    response = Mock()

    remaining = MAX_BYTES + 1

    def read_chunk(size):

        nonlocal remaining

        amount = min(
            size,
            remaining,
        )

        remaining -= amount

        return b"x" * amount

    response.read1.side_effect = read_chunk

    with pytest.raises(
        ScraperSizeError
    ):

        read_response_body(

            response,

            time.monotonic() + 10,
        )


def test_transient_failure_retry():

    success = {

        "status": 200,

        "content_type": "text/plain",

        "body": DOCUMENT_TEXT.encode(),
    }

    with patch(

        "app.rag.scraper.authorize_source",

        return_value=official_source(),
    ):

        with patch(

            "app.rag.scraper.resolve_public_addresses",

            return_value=["8.8.8.8"],
        ):

            with patch(

                "app.rag.scraper.request_pinned_url",

                side_effect=[

                    RetryableHTTPError(503),

                    success,
                ],
            ) as request:

                with patch(

                    "app.rag.scraper.time.sleep"
                ):

                    result = request_with_retries(

                        "slack",

                        official_source(),

                        time.monotonic() + 30,
                    )

    assert result["status"] == 200

    assert request.call_count == 2


def test_security_failure_not_retried():

    with patch(

        "app.rag.scraper.authorize_source",

        return_value=official_source(),
    ):

        with patch(

            "app.rag.scraper.resolve_public_addresses",

            side_effect=ScraperSecurityError(
                "Unsafe DNS"
            ),
        ) as dns:

            with pytest.raises(
                ScraperSecurityError
            ):

                request_with_retries(

                    "slack",

                    official_source(),

                    time.monotonic() + 30,
                )

    assert dns.call_count == 1


def test_permanent_http_error_not_retried():

    with patch(

        "app.rag.scraper.authorize_source",

        return_value=official_source(),
    ):

        with patch(

            "app.rag.scraper.resolve_public_addresses",

            return_value=["8.8.8.8"],
        ):

            with patch(

                "app.rag.scraper.request_pinned_url",

                side_effect=ScraperHTTPError(404),
            ) as request:

                with pytest.raises(
                    ScraperHTTPError
                ):

                    request_with_retries(

                        "slack",

                        official_source(),

                        time.monotonic() + 30,
                    )

    assert request.call_count == 1


def test_legacy_provider_inference():

    assert infer_provider_from_url(

        SLACK_URL

    ) == "slack"


def test_unknown_legacy_provider_rejected():

    with pytest.raises(
        ScraperAuthorizationError
    ):

        infer_provider_from_url(
            UNKNOWN_URL
        )


def test_complete_mocked_scrape():

    body = DOCUMENT_TEXT.encode(
        "utf-8"
    )

    response = {

        "status": 200,

        "content_type": "text/plain",

        "charset": "utf-8",

        "body": body,

        "bytes_downloaded": len(body),
    }

    with patch(

        "app.rag.scraper.request_with_retries",

        return_value=response,
    ):

        document = scrape_document(

            SLACK_URL,

            provider="slack",
        )

    assert document["url"] == SLACK_URL

    assert document["text"]

    assert document["official"] is True

    assert document["storage_metadata"][
        "storage_scope"
    ] == "shared"

    assert document["storage_metadata"][
        "session_id"
    ] is None


def test_revocation_during_fetch():

    body = DOCUMENT_TEXT.encode()

    response = {

        "status": 200,

        "content_type": "text/plain",

        "charset": "utf-8",

        "body": body,

        "bytes_downloaded": len(body),
    }

    with patch(

        "app.rag.scraper.authorize_source",

        side_effect=[

            official_source(),

            ScraperAuthorizationError(
                "Authorization revoked"
            ),
        ],
    ):

        with patch(

            "app.rag.scraper.request_with_retries",

            return_value=response,
        ):

            with pytest.raises(
                ScraperAuthorizationError
            ):

                scrape_document(

                    SLACK_URL,

                    provider="slack",
                )


def test_redirect_loop():

    response = {

        "status": 302,

        "redirect": SLACK_URL,
    }

    with patch(

        "app.rag.scraper.request_with_retries",

        return_value=response,
    ):

        with pytest.raises(
            ScraperSecurityError
        ):

            scrape_document(

                SLACK_URL,

                provider="slack",
            )
