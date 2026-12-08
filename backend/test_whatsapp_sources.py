import httpx
from bs4 import BeautifulSoup

from app.rag.sources import get_sources


def main():
    urls = get_sources("whatsapp")
    print("Configured sources:", len(urls))
    for url in urls:
        print("\n" + "=" * 70)
        print("Requested URL:", url)
        try:
            response = httpx.get(
                url,
                follow_redirects=False,
                timeout=30,
                headers={
                    "User-Agent": "Mozilla/5.0"
                },
            )
            print("HTTP status:", response.status_code)
            print("Redirect:", response.headers.get("location"))
            print("Content type:", response.headers.get("content-type"))
            soup = BeautifulSoup(
                response.text,
                "html.parser"
            )
            text = soup.get_text(" ", strip=True)
            print("Text length:", len(text))
            print("Preview:", text[:500])
        except Exception as exc:
            print("ERROR:", str(exc))


if __name__ == '__main__':
    main()
