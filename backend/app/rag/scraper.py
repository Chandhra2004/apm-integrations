
import httpx
from bs4 import BeautifulSoup


def scrape_document(url: str) -> dict:
    response = httpx.get(
        url,
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "APM-Integrations-Research/0.1"
        }
    )

    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    title = (
        soup.title.get_text(strip=True)
        if soup.title
        else url
    )

    for tag in soup.select(
        "script, style, nav, footer, header, aside, noscript"
    ):
        tag.decompose()

    content = (
        soup.find("main")
        or soup.find("article")
        or soup.body
    )

    if content is None:
        raise ValueError("No document content found")

    text = content.get_text(
        separator="\n",
        strip=True
    )

    if len(text) < 200:
        raise ValueError("Insufficient document content")

    return {
        "url": str(response.url),
        "title": title,
        "text": text
    }
