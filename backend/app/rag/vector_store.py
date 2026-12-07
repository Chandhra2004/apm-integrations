
import json
import numpy as np

from datetime import datetime, timezone

from app.database import SessionLocal, DocumentChunk


def store_document(
    provider: str,
    document: dict,
    chunks: list[str],
    embeddings
):
    db = SessionLocal()

    try:
        db.query(DocumentChunk).filter(
            DocumentChunk.provider == provider.lower(),
            DocumentChunk.source_url == document["url"]
        ).delete()

        for index, (chunk, embedding) in enumerate(
            zip(chunks, embeddings)
        ):
            record = DocumentChunk(
                provider=provider.lower(),
                source_url=document["url"],
                title=document["title"],
                content=chunk,
                embedding=json.dumps(
                    embedding.tolist()
                ),
                chunk_index=index,
                retrieved_at=datetime.now(
                    timezone.utc
                ).isoformat()
            )

            db.add(record)

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def similarity_search(
    query_embedding,
    provider: str,
    top_k: int = 6
):
    db = SessionLocal()

    try:
        documents = db.query(DocumentChunk).filter(
            DocumentChunk.provider == provider.lower()
        ).all()

        if not documents:
            return []

        vectors = np.array([
            json.loads(doc.embedding)
            for doc in documents
        ], dtype=np.float32)

        scores = vectors @ query_embedding

        indices = np.argsort(scores)[::-1][:top_k]

        return [
            {
                "id": documents[i].id,
                "provider": documents[i].provider,
                "title": documents[i].title,
                "source_url": documents[i].source_url,
                "content": documents[i].content,
                "retrieved_at": documents[i].retrieved_at,
                "score": round(float(scores[i]), 4)
            }
            for i in indices
        ]

    finally:
        db.close()
