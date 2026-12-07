
from app.rag.embeddings import embed_query
from app.rag.vector_store import similarity_search


def retrieve_documents(
    provider: str,
    query: str,
    top_k: int = 6
):
    embedding = embed_query(query)

    return similarity_search(
        query_embedding=embedding,
        provider=provider.strip().lower(),
        top_k=top_k
    )
