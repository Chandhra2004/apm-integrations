import json
import traceback

from app.rag.sources import get_sources
from app.rag.discovery import discover_sources
from app.rag.ingestion import ingest_provider
from app.rag.retriever import retrieve_documents
from app.database import SessionLocal, DocumentChunk


PROVIDER = "whatsapp"


def display(title, result):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False,
        default=str,
    ))


# Step 1: Configured documentation
try:
    sources = get_sources(PROVIDER)

    display("1. CONFIGURED SOURCES", sources)

except Exception:
    traceback.print_exc()


# Step 2: Source discovery
try:
    discovery = discover_sources(PROVIDER)

    display("2. DISCOVERY RESULT", discovery)

except Exception:
    traceback.print_exc()


# Step 3: Documentation ingestion
try:
    ingestion = ingest_provider(PROVIDER)

    display("3. INGESTION RESULT", ingestion)

except Exception:
    traceback.print_exc()


# Step 4: Database verification
try:
    with SessionLocal() as db:

        count = db.query(DocumentChunk).filter(
            DocumentChunk.provider == PROVIDER
        ).count()

        providers = db.query(
            DocumentChunk.provider
        ).distinct().all()

        display("4. DATABASE STATUS", {
            "whatsapp_chunks": count,
            "indexed_providers": [
                row[0] for row in providers
            ],
        })

except Exception:
    traceback.print_exc()


# Step 5: Evidence retrieval
try:
    evidence = retrieve_documents(
        provider=PROVIDER,
        query=(
            "WhatsApp Business Platform Cloud API "
            "access tokens permissions app registration "
            "embedded signup"
        ),
        top_k=6,
    )

    display("5. RETRIEVAL RESULT", {
        "total_chunks": len(evidence),
        "evidence": evidence,
    })

except Exception:
    traceback.print_exc()