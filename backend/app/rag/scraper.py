
import ipaddress
import socket
from urllib.parse import urlparse, urljoin

import httpx
from bs4 import BeautifulSoup


MAX_BYTES = 2_000_000
MAX_REDIRECTS = 4


def validate_url(url: str, allowed_hosts=None):
    parsed = urlparse(url)

    if parsed.scheme != "https":
        raise ValueError("Only HTTPS URLs are allowed")

    if parsed.username or parsed.password:
        raise ValueError("Credentials in URLs are not allowed")

    if parsed.port not in (None, 443):
        raise ValueError("Unsupported port")

    host = parsed.hostname

    if not host:
        raise ValueError("Invalid hostname")

    if allowed_hosts and host.lower() not in allowed_hosts:
        raise ValueError("Domain is not approved")

    addresses = socket.getaddrinfo(
        host,
        443,
        type=socket.SOCK_STREAM
    )

    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])

        if not ip.is_global:
            raise ValueError("Non-public network address blocked")


def scrape_document(url: str, allowed_hosts=None) -> dict:

    current_url = url

    with httpx.Client(
        timeout=20.0,
        follow_redirects=False,
        trust_env=False,
        headers={
            "User-Agent": "APM-Integrations-Research/0.2"
        }
    ) as client:

        for _ in range(MAX_REDIRECTS + 1):

            validate_url(current_url, allowed_hosts)

            with client.stream("GET", current_url) as response:

                if response.is_redirect:
                    location = response.headers.get("location")

                    if not location:
                        raise ValueError("Invalid redirect")

                    current_url = urljoin(
                        current_url,
                        location
                    )
                    continue

                response.raise_for_status()

                content_type = response.headers.get(
                    "content-type", ""
                ).lower()

                if "html" not in content_type:
                    raise ValueError("Unsupported content type")

                content = bytearray()

                for block in response.iter_bytes():
                    content.extend(block)

                    if len(content) > MAX_BYTES:
                        raise ValueError("Document too large")

                html = bytes(content)
                break

        else:
            raise ValueError("Too many redirects")

    soup = BeautifulSoup(html, "html.parser")

    title = (
        soup.title.get_text(strip=True)
        if soup.title
        else current_url
    )

    for tag in soup.select(
        "script, style, nav, footer, header, aside, noscript"
    ):
        tag.decompose()

    main = (
        soup.find("main")
        or soup.find("article")
        or soup.body
    )

    if main is None:
        raise ValueError("No document content found")

    text = main.get_text(
        separator="\n",
        strip=True
    )

    if len(text) < 200:
        raise ValueError("Insufficient document content")

    return {
        "url": current_url,
        "title": title,
        "text": text
    }
