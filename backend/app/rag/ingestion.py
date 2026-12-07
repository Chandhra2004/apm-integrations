
from app.database import init_db
from app.rag.sources import get_sources
from app.rag.scraper import scrape_document
from app.rag.chunker import chunk_text
from app.rag.embeddings import embed_texts
from app.rag.vector_store import store_document


def ingest_provider(provider: str) -> dict:
    provider = provider.strip().lower()

    sources = get_sources(provider)

    if not sources:
        return {
            "provider": provider,
            "status": "no_sources",
            "message": "No curated documentation sources found."
        }

    init_db()

    results = []

    for url in sources:
        try:
            document = scrape_document(url)

            chunks = chunk_text(document["text"])

            if not chunks:
                raise ValueError("No chunks extracted")

            embeddings = embed_texts(chunks)

            store_document(
                provider,
                document,
                chunks,
                embeddings
            )

            results.append({
                "url": url,
                "status": "success",
                "chunks": len(chunks)
            })

        except Exception as exc:
            results.append({
                "url": url,
                "status": "failed",
                "error": str(exc)
            })

    successful = sum(
        item["status"] == "success"
        for item in results
    )

    status = (
        "success" if successful == len(sources)
        else "partial" if successful
        else "failed"
    )

    return {
        "provider": provider,
        "status": status,
        "successful_sources": successful,
        "total_sources": len(sources),
        "results": results
    }


if __name__ == "__main__":
    import sys
    import json

    provider = (
        sys.argv[1] if len(sys.argv) > 1 else "slack"
    )

    print(json.dumps(
        ingest_provider(provider),
        indent=2
    ))
