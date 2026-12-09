
import hashlib
import os
import re
from collections import Counter
from functools import lru_cache
from math import sqrt

import numpy as np

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSION = 384
USE_HASHING = os.getenv("APM_EMBEDDING_BACKEND") == "hashing"
ACTIVE_MODEL_NAME = "hashed-terms-v1" if USE_HASHING else MODEL_NAME
TOKEN_PATTERN = re.compile(r"\w+", re.UNICODE)


@lru_cache(maxsize=1)
def get_embedding_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(
        MODEL_NAME,
        device="cpu"
    )


def hash_terms(text: str) -> np.ndarray:
    """Map terms to a compact vector for memory-constrained deployments."""
    normalized = text.casefold().strip()
    terms = TOKEN_PATTERN.findall(normalized)
    if not terms and normalized:
        terms = [normalized]
    features = Counter(terms)
    features.update(f"{left} {right}" for left, right in zip(terms, terms[1:]))
    vector = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)

    for term, count in features.items():
        digest = hashlib.blake2b(term.encode("utf-8"), digest_size=4).digest()
        index = int.from_bytes(digest, "little") % EMBEDDING_DIMENSION
        vector[index] += sqrt(count)

    norm = np.linalg.norm(vector)
    if norm:
        vector /= norm
    return vector


def embed_texts(texts: list[str]):
    if USE_HASHING:
        return np.asarray([hash_terms(text) for text in texts], dtype=np.float32).reshape(
            -1, EMBEDDING_DIMENSION
        )

    model = get_embedding_model()

    return model.encode(
        texts,
        normalize_embeddings=True,
        show_progress_bar=False
    )


def embed_query(query: str):
    return embed_texts([query])[0]
