
"""
APM Integrations - Secure Vector Store.

Phase 5B:
- Shared official evidence.
- Session-scoped private evidence.
- Active source approval validation.
- Approval generation validation.
- Expired and revoked evidence exclusion.
- Local NumPy cosine similarity.
- Shared and private result merging.
- Source trust metadata.
- Duplicate prevention.
- Legacy RAG compatibility.

No paid vector database or embedding API required.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time

from datetime import datetime, timezone

import numpy as np

from app.database import (
    SessionLocal,
    DocumentChunk,
    SessionDocumentChunk,
    init_db,
    query_session_document_chunks,
)

from app.rag.domain_registry import (
    normalize_provider_name,
    normalize_source_url,
    validate_session_id,
    hash_session_id,
    classify_source,
    is_curated_official_source,
)
from app.rag.embeddings import ACTIVE_MODEL_NAME


logger = logging.getLogger(__name__)


# ============================================================
# Configuration
# ============================================================

EMBEDDING_DIMENSION = 384

DEFAULT_TOP_K = 6

MAX_TOP_K = 100

MAX_INDEXED_CHUNKS = 50_000

DATABASE_BATCH_SIZE = 256

SIMILARITY_BATCH_SIZE = 256

MINIMUM_VECTOR_NORM = 1e-12

DEFAULT_MIN_SCORE = -1.0

MAX_CONTENT_LENGTH = 500_000


# ============================================================
# Exceptions
# ============================================================

class VectorStoreError(Exception):
    """Base vector store exception."""


class VectorValidationError(VectorStoreError):
    """Invalid query or document embedding."""


class VectorAuthorizationError(VectorStoreError):
    """Unauthorized evidence access."""


class VectorStorageError(VectorStoreError):
    """Vector storage failure."""


class VectorCapacityError(VectorStoreError):
    """Configured retrieval capacity exceeded."""


# ============================================================
# General utilities
# ============================================================

def utc_now() -> datetime:

    return datetime.now(timezone.utc)


def utc_now_iso() -> str:

    return utc_now().isoformat()


def parse_datetime(value) -> datetime | None:

    if not value:

        return None

    try:

        if isinstance(value, datetime):

            parsed = value

        else:

            parsed = datetime.fromisoformat(
                str(value).replace("Z", "+00:00")
            )

        if parsed.tzinfo is None:

            return None

        return parsed.astimezone(
            timezone.utc
        )

    except (TypeError, ValueError):

        return None


def is_expired(value) -> bool:

    expires_at = parse_datetime(
        value
    )

    return (
        expires_at is None
        or expires_at <= utc_now()
    )


def content_fingerprint(content: str) -> str:

    normalized = " ".join(
        content.split()
    )

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


def safe_provider_name(provider: str) -> str:

    return normalize_provider_name(
        provider
    )


# ============================================================
# Embedding validation
# ============================================================

def validate_embedding(
    embedding,
    *,
    expected_dimension: int = EMBEDDING_DIMENSION,
) -> np.ndarray:

    """
    Convert an embedding into a normalized
    float32 NumPy vector.

    Reject malformed, non-finite, zero-length
    and incompatible embeddings.
    """

    if isinstance(embedding, str):

        try:

            embedding = json.loads(
                embedding
            )

        except (TypeError, ValueError) as exc:

            raise VectorValidationError(
                "Invalid serialized embedding"
            ) from exc

    try:

        raw = np.asarray(
            embedding
        )

        if raw.dtype.kind not in {
            "i",
            "u",
            "f",
        }:

            raise VectorValidationError(
                "Embedding must contain numeric values"
            )

        vector = raw.astype(
            np.float64
        )

    except (TypeError, ValueError) as exc:

        raise VectorValidationError(
            "Embedding must contain numeric values"
        ) from exc

    if vector.ndim != 1:

        raise VectorValidationError(
            "Embedding must be one-dimensional"
        )

    if vector.shape[0] != expected_dimension:

        raise VectorValidationError(
            f"Expected {expected_dimension} dimensions"
        )

    if not np.all(
        np.isfinite(vector)
    ):

        raise VectorValidationError(
            "Embedding contains non-finite values"
        )

    # Scale first to avoid overflow while
    # calculating the vector magnitude.

    scale = float(
        np.max(np.abs(vector))
    )

    if (
        not math.isfinite(scale)
        or scale <= MINIMUM_VECTOR_NORM
    ):

        raise VectorValidationError(
            "Zero or invalid embedding magnitude"
        )

    vector = vector / scale

    magnitude = float(
        np.linalg.norm(vector)
    )

    if (
        not math.isfinite(magnitude)
        or magnitude <= MINIMUM_VECTOR_NORM
    ):

        raise VectorValidationError(
            "Invalid embedding magnitude"
        )

    return (
        vector / magnitude
    ).astype(np.float32)


def validate_query_parameters(
    provider: str,
    query_embedding,
    top_k: int,
    session_id: str | None,
    min_score: float,
) -> tuple[str, np.ndarray]:

    provider = safe_provider_name(
        provider
    )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    if (
        isinstance(top_k, bool)
        or not isinstance(top_k, int)
        or not 1 <= top_k <= MAX_TOP_K
    ):

        raise VectorValidationError(
            f"top_k must be between 1 and {MAX_TOP_K}"
        )

    if (
        isinstance(min_score, bool)
        or not isinstance(min_score, (int, float))
        or not math.isfinite(min_score)
        or not -1.0 <= min_score <= 1.0
    ):

        raise VectorValidationError(
            "min_score must be between -1 and 1"
        )

    vector = validate_embedding(
        query_embedding
    )

    return provider, vector


# ============================================================
# Source authorization
# ============================================================

def get_source_authorization(
    provider: str,
    source_url: str,
    session_id: str | None = None,
) -> dict | None:

    """
    Check current source authorization.

    Retrieval does not make network requests.
    DNS and IP validation belong to the scraper.

    Any authorization failure is handled
    conservatively by excluding the source.
    """

    try:

        decision = classify_source(
            provider,
            source_url,
            session_id=session_id,
            resolve_dns=False,
        )

    except Exception as exc:

        logger.warning(
            "Source authorization failed "
            "provider=%s error=%s",
            provider,
            type(exc).__name__,
        )

        return None

    if not decision.get(
        "eligible_for_research",
        False,
    ):

        return None

    if decision.get("trust_status") not in {
        "official",
        "user_confirmed",
    }:

        return None

    return decision


def is_shared_source_authorized(
    provider: str,
    source_url: str,
    session_id: str | None = None,
    original_source_url: str | None = None,
) -> bool:

    """
    Shared evidence must remain official
    under the current curated domain policy.

    A user-confirmed URL cannot become
    shared evidence merely because the
    current session approved it.
    """

    urls = [
        source_url
    ]

    if (
        original_source_url
        and original_source_url != source_url
    ):

        urls.append(
            original_source_url
        )

    for url in urls:

        try:

            url = normalize_source_url(
                url
            )

            if not is_curated_official_source(
                provider,
                url,
            ):

                return False

        except Exception:

            return False

        decision = get_source_authorization(
            provider,
            url,
            session_id,
        )

        if decision is None:

            return False

        if decision.get(
            "trust_status"
        ) != "official":

            return False

    return True


def is_session_source_authorized(
    provider: str,
    source_url: str,
    session_id: str | None,
) -> bool:

    if session_id is None:

        return False

    decision = get_source_authorization(
        provider,
        source_url,
        session_id,
    )

    if decision is None:

        return False

    if decision.get(
        "trust_status"
    ) != "user_confirmed":

        return False

    if is_expired(
        decision.get("expires_at")
    ):

        return False

    return True


# ============================================================
# Shared evidence queries
# ============================================================

def query_shared_chunks(
    db,
    provider: str,
):

    """
    Query only explicitly official evidence.

    Legacy chunks remain in the database,
    but are not eligible for retrieval.
    """

    return db.query(
        DocumentChunk
    ).filter(
        DocumentChunk.provider == provider,
        DocumentChunk.trust_status == "official",
        DocumentChunk.is_current.is_(True),
    )


def serialize_shared_chunk(
    row,
) -> dict:

    return {
        "id": row.id,
        "chunk_id": f"shared:{row.id}",
        "provider": row.provider,
        "title": row.title,
        "source_url": row.source_url,
        "original_source_url": getattr(
            row,
            "original_source_url",
            None,
        ),
        "content": row.content,
        "chunk_index": row.chunk_index,
        "retrieved_at": row.retrieved_at,
        "verified_at": getattr(
            row,
            "verified_at",
            None,
        ),
        "content_type": getattr(
            row,
            "content_type",
            None,
        ),
        "source_hostname": getattr(
            row,
            "source_hostname",
            None,
        ),
        "trust_status": "official",
        "source_trust": "official",
        "storage_scope": "shared",
        "official": True,
        "publication_eligible": True,
        "expires_at": None,
    }


# ============================================================
# Session evidence queries
# ============================================================

def query_private_chunks(
    db,
    provider: str,
    session_id: str,
):

    """
    Reuse the secure database query from
    Phase 5B File 2.

    It joins session_document_chunks with
    approved_sources and checks:

    - Exact provider.
    - Matching session hash.
    - Active approval.
    - User-confirmed trust.
    - Approval expiry.
    - Document expiry.
    - Approval generation.
    - Exact approved source URL.
    """

    validate_session_id(
        session_id
    )

    return query_session_document_chunks(
        db,
        provider,
        session_id,
    )


def serialize_private_chunk(
    row,
) -> dict:

    """
    Do not expose internal approval IDs,
    session hashes or raw session tokens.
    """

    return {
        "id": f"session:{row.id}",
        "chunk_id": f"session:{row.id}",
        "provider": row.provider,
        "title": row.title,
        "source_url": row.source_url,
        "content": row.content,
        "chunk_index": row.chunk_index,
        "retrieved_at": row.retrieved_at,
        "content_type": row.content_type,
        "source_hostname": row.source_hostname,
        "trust_status": "user_confirmed",
        "source_trust": "user_confirmed",
        "storage_scope": "session",
        "official": False,
        "publication_eligible": False,
        "approval_confirmed_at": getattr(row, "approval_confirmed_at", None),
        "expires_at": row.expires_at,
    }


def valid_private_row(
    row,
    provider: str,
    session_id: str,
) -> bool:

    """
    Additional defense-in-depth checks
    after the database approval join.
    """

    if row.provider != provider:

        return False

    if row.session_hash != hash_session_id(
        session_id
    ):

        return False

    if row.trust_status != "user_confirmed":

        return False

    if is_expired(
        row.expires_at
    ):

        return False

    try:

        approved_url = normalize_source_url(
            row.approved_source_url
        )

        final_url = normalize_source_url(
            row.source_url
        )

    except Exception:

        return False

    # File 6 deliberately disallows
    # redirected private evidence.
    # Maintain the same restriction here.

    if approved_url != final_url:

        return False

    return True


# ============================================================
# Evidence content validation
# ============================================================

def valid_chunk_content(
    content,
) -> bool:

    return (
        isinstance(content, str)
        and bool(content.strip())
        and len(content) <= MAX_CONTENT_LENGTH
        and "\x00" not in content
    )


# ============================================================
# Authorized vector loading
# ============================================================

def iter_authorized_vectors(
    provider: str,
    session_id: str | None = None,
    *,
    include_shared: bool = True,
    include_session: bool = True,
    diagnostics: dict | None = None,
):

    """
    Stream authorized database rows.

    Source authorization is cached only
    within this retrieval operation.

    Selected evidence is revalidated
    before returning it to the caller.
    """

    provider = safe_provider_name(
        provider
    )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    if diagnostics is None:

        diagnostics = {}

    diagnostics.setdefault(
        "scanned_chunks",
        0,
    )

    diagnostics.setdefault(
        "invalid_embeddings",
        0,
    )

    diagnostics.setdefault(
        "unauthorized_chunks",
        0,
    )

    diagnostics.setdefault(
        "invalid_content",
        0,
    )

    authorization_cache = {}

    def increment_scan():

        diagnostics["scanned_chunks"] += 1

        if (
            diagnostics["scanned_chunks"]
            > MAX_INDEXED_CHUNKS
        ):

            raise VectorCapacityError(
                "Provider index exceeds the configured "
                "retrieval capacity"
            )

    with SessionLocal() as db:

        # ----------------------------------------------------
        # Shared official documentation.
        # ----------------------------------------------------

        if include_shared:

            rows = query_shared_chunks(
                db,
                provider,
            ).order_by(
                DocumentChunk.id
            ).yield_per(
                DATABASE_BATCH_SIZE
            )

            for row in rows:

                increment_scan()

                original_url = getattr(
                    row,
                    "original_source_url",
                    None,
                )

                cache_key = (
                    "shared",
                    row.source_url,
                    original_url,
                )

                if cache_key not in authorization_cache:

                    authorization_cache[cache_key] = (
                        is_shared_source_authorized(
                            provider,
                            row.source_url,
                            session_id,
                            original_url,
                        )
                    )

                if not authorization_cache[cache_key]:

                    diagnostics[
                        "unauthorized_chunks"
                    ] += 1

                    continue

                if not valid_chunk_content(
                    row.content
                ):

                    diagnostics[
                        "invalid_content"
                    ] += 1

                    continue

                try:

                    vector = validate_embedding(
                        row.embedding
                    )

                except VectorValidationError:

                    diagnostics[
                        "invalid_embeddings"
                    ] += 1

                    continue

                yield (
                    serialize_shared_chunk(row),
                    vector,
                )

        # ----------------------------------------------------
        # Authorized private session documentation.
        # ----------------------------------------------------

        if (
            include_session
            and session_id is not None
        ):

            rows = query_private_chunks(
                db,
                provider,
                session_id,
            ).order_by(
                SessionDocumentChunk.id
            ).yield_per(
                DATABASE_BATCH_SIZE
            )

            for row in rows:

                increment_scan()

                if not valid_private_row(
                    row,
                    provider,
                    session_id,
                ):

                    diagnostics[
                        "unauthorized_chunks"
                    ] += 1

                    continue

                cache_key = (
                    "session",
                    row.source_url,
                )

                if cache_key not in authorization_cache:

                    authorization_cache[cache_key] = (
                        is_session_source_authorized(
                            provider,
                            row.source_url,
                            session_id,
                        )
                    )

                if not authorization_cache[cache_key]:

                    diagnostics[
                        "unauthorized_chunks"
                    ] += 1

                    continue

                if not valid_chunk_content(
                    row.content
                ):

                    diagnostics[
                        "invalid_content"
                    ] += 1

                    continue

                try:

                    vector = validate_embedding(
                        row.embedding
                    )

                except VectorValidationError:

                    diagnostics[
                        "invalid_embeddings"
                    ] += 1

                    continue

                yield (
                    serialize_private_chunk(row),
                    vector,
                )


# ============================================================
# Local similarity calculations
# ============================================================

def cosine_similarity(
    query_embedding,
    document_embedding,
) -> float:

    """
    Cosine similarity between two vectors.

    Normalized vectors allow the use of
    an efficient dot product.
    """

    query_vector = validate_embedding(
        query_embedding
    )

    document_vector = validate_embedding(
        document_embedding
    )

    score = float(
        np.dot(
            query_vector,
            document_vector,
        )
    )

    return float(
        np.clip(
            score,
            -1.0,
            1.0,
        )
    )


def calculate_batch_similarity(
    query_vector: np.ndarray,
    document_vectors: list[np.ndarray],
) -> np.ndarray:

    if not document_vectors:

        return np.empty(
            0,
            dtype=np.float32,
        )

    matrix = np.stack(
        document_vectors,
        axis=0,
    )

    scores = matrix @ query_vector

    return np.clip(
        scores,
        -1.0,
        1.0,
    )


# ============================================================
# Candidate ranking
# ============================================================

def ranking_key(
    candidate: dict,
) -> tuple:

    """
    Rank primarily by semantic similarity.

    Prefer official evidence when similarity
    scores are equal.

    Trust does not artificially increase
    the actual similarity score.
    """

    official_priority = (
        0
        if candidate.get("official")
        else 1
    )

    return (
        -float(candidate["score"]),
        official_priority,
        candidate.get("source_url", ""),
        candidate.get("chunk_index", 0),
        str(candidate.get("chunk_id", "")),
    )


def deduplicate_results(
    candidates: list[dict],
) -> list[dict]:

    """
    Remove duplicate evidence from the
    same normalized URL and identical content.

    Preserve independent sources even if
    their documentation contains similar text.
    """

    seen = set()

    unique = []

    for candidate in sorted(
        candidates,
        key=ranking_key,
    ):

        try:

            source_url = normalize_source_url(
                candidate["source_url"]
            )

        except Exception:

            continue

        identity = (
            source_url,
            content_fingerprint(
                candidate["content"]
            ),
        )

        if identity in seen:

            continue

        seen.add(
            identity
        )

        unique.append(
            candidate
        )

    return unique


# ============================================================
# Final evidence revalidation
# ============================================================

def revalidate_shared_result(
    db,
    candidate: dict,
    provider: str,
    session_id: str | None,
) -> bool:

    row = query_shared_chunks(
        db,
        provider,
    ).filter(
        DocumentChunk.id == candidate["id"],
    ).first()

    if row is None:

        return False

    if row.source_url != candidate["source_url"]:

        return False

    if row.content != candidate["content"]:

        return False

    if row.retrieved_at != candidate["retrieved_at"]:

        return False

    return is_shared_source_authorized(
        provider,
        row.source_url,
        session_id,
        getattr(
            row,
            "original_source_url",
            None,
        ),
    )


def revalidate_private_result(
    db,
    candidate: dict,
    provider: str,
    session_id: str | None,
) -> bool:

    if session_id is None:

        return False

    identifier = str(
        candidate.get("id", "")
    )

    if not identifier.startswith(
        "session:"
    ):

        return False

    try:

        chunk_id = int(
            identifier.split(":", 1)[1]
        )

    except (TypeError, ValueError):

        return False

    # The approval join is performed again
    # using the latest database transaction.

    row = query_private_chunks(
        db,
        provider,
        session_id,
    ).filter(
        SessionDocumentChunk.id == chunk_id,
    ).first()

    if row is None:

        return False

    if not valid_private_row(
        row,
        provider,
        session_id,
    ):

        return False

    if row.source_url != candidate["source_url"]:

        return False

    if row.content != candidate["content"]:

        return False

    if row.retrieved_at != candidate["retrieved_at"]:

        return False

    return is_session_source_authorized(
        provider,
        row.source_url,
        session_id,
    )


def revalidate_results(
    candidates: list[dict],
    provider: str,
    session_id: str | None,
    top_k: int,
) -> list[dict]:

    accepted = []

    for candidate in candidates:

        # A fresh session for each selected
        # candidate reduces the chance of
        # reading stale approval snapshots.

        with SessionLocal() as db:

            scope = candidate.get(
                "storage_scope"
            )

            if scope == "shared":

                valid = revalidate_shared_result(
                    db,
                    candidate,
                    provider,
                    session_id,
                )

            elif scope == "session":

                valid = revalidate_private_result(
                    db,
                    candidate,
                    provider,
                    session_id,
                )

            else:

                valid = False

        if not valid:

            continue

        result = dict(
            candidate
        )

        result["score"] = round(
            float(result["score"]),
            4,
        )

        result["similarity_score"] = result[
            "score"
        ]

        accepted.append(
            result
        )

        if len(accepted) >= top_k:

            break

    return accepted


# ============================================================
# Secure similarity search
# ============================================================

def similarity_search(
    query_embedding,
    provider: str,
    top_k: int = DEFAULT_TOP_K,
    *,
    session_id: str | None = None,
    include_shared: bool = True,
    include_session: bool = True,
    min_score: float = DEFAULT_MIN_SCORE,
) -> list[dict]:

    """
    Backward-compatible similarity search.

    Existing usage:

        similarity_search(
            query_embedding,
            "slack",
            top_k=6,
        )

    Session-aware usage:

        similarity_search(
            query_embedding,
            "unknownapp",
            top_k=6,
            session_id=session_id,
        )

    Official-only usage:

        similarity_search(
            query_embedding,
            "slack",
            include_session=False,
        )

    Private-only usage:

        similarity_search(
            query_embedding,
            "unknownapp",
            session_id=session_id,
            include_shared=False,
        )
    """

    result = similarity_search_with_diagnostics(
        query_embedding=query_embedding,
        provider=provider,
        top_k=top_k,
        session_id=session_id,
        include_shared=include_shared,
        include_session=include_session,
        min_score=min_score,
    )

    return result["results"]


def similarity_search_with_diagnostics(
    query_embedding,
    provider: str,
    top_k: int = DEFAULT_TOP_K,
    *,
    session_id: str | None = None,
    include_shared: bool = True,
    include_session: bool = True,
    min_score: float = DEFAULT_MIN_SCORE,
) -> dict:

    started_at = time.monotonic()

    provider, query_vector = (
        validate_query_parameters(
            provider,
            query_embedding,
            top_k,
            session_id,
            min_score,
        )
    )

    if (
        not isinstance(include_shared, bool)
        or not isinstance(include_session, bool)
    ):

        raise VectorValidationError(
            "Storage scope flags must be boolean"
        )

    if (
        not include_shared
        and include_session
        and session_id is None
    ):

        raise VectorAuthorizationError(
            "Private retrieval requires a session"
        )

    init_db()

    diagnostics = {
        "scanned_chunks": 0,
        "invalid_embeddings": 0,
        "unauthorized_chunks": 0,
        "invalid_content": 0,
        "eligible_chunks": 0,
        "below_minimum_score": 0,
    }

    candidates = []

    batch_metadata = []

    batch_vectors = []

    # Keep a bounded number of ranked
    # candidates for final revalidation.

    candidate_limit = min(
        MAX_INDEXED_CHUNKS,
        max(top_k * 10, 100),
    )

    def process_batch():

        if not batch_vectors:

            return

        scores = calculate_batch_similarity(
            query_vector,
            batch_vectors,
        )

        for metadata, score in zip(
            batch_metadata,
            scores,
        ):

            score = float(
                score
            )

            if not math.isfinite(score):

                continue

            if score < min_score:

                diagnostics[
                    "below_minimum_score"
                ] += 1

                continue

            candidate = dict(
                metadata
            )

            candidate["score"] = score

            candidates.append(
                candidate
            )

        # Deduplicate before pruning so
        # repeated chunks do not consume
        # the entire candidate budget.

        candidates[:] = deduplicate_results(
            candidates
        )[:candidate_limit]

        batch_metadata.clear()

        batch_vectors.clear()

    stream = iter_authorized_vectors(
        provider,
        session_id,
        include_shared=include_shared,
        include_session=include_session,
        diagnostics=diagnostics,
    )

    try:

        for metadata, vector in stream:

            diagnostics[
                "eligible_chunks"
            ] += 1

            batch_metadata.append(
                metadata
            )

            batch_vectors.append(
                vector
            )

            if (
                len(batch_vectors)
                >= SIMILARITY_BATCH_SIZE
            ):

                process_batch()

        process_batch()

    finally:

        stream.close()

    ranked = deduplicate_results(
        candidates
    )

    results = revalidate_results(
        ranked,
        provider,
        session_id,
        top_k,
    )

    shared_count = sum(
        result["storage_scope"] == "shared"
        for result in results
    )

    session_count = sum(
        result["storage_scope"] == "session"
        for result in results
    )

    diagnostics.update({
        "returned_chunks": len(results),
        "shared_results": shared_count,
        "session_results": session_count,
        "requested_top_k": top_k,
        "candidate_limit": candidate_limit,
        "session_enabled": (
            session_id is not None
            and include_session
        ),
        "duration_seconds": round(
            time.monotonic() - started_at,
            3,
        ),
    })

    logger.info(
        "Vector search provider=%s "
        "scanned=%s returned=%s shared=%s session=%s",
        provider,
        diagnostics["scanned_chunks"],
        len(results),
        shared_count,
        session_count,
    )

    return {
        "provider": provider,
        "results": results,
        "diagnostics": diagnostics,
    }


# ============================================================
# Backward-compatible document storage
# ============================================================

def store_document(
    provider: str,
    document: dict,
    chunks,
    embeddings,
    *,
    session_id: str | None = None,
    original_approval: dict | None = None,
) -> dict:

    """
    Preserve the original store_document()
    interface while routing writes through
    the secure ingestion implementation.

    Only trusted internal ingestion code
    should call this function.

    Never expose this function directly
    as a public API or MCP tool.
    """

    from app.rag.ingestion import (
        store_ingested_document,
        reauthorize_source,
        validate_document,
    )

    provider = safe_provider_name(
        provider
    )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    if not isinstance(document, dict):

        raise VectorStorageError(
            "Invalid document"
        )

    document = dict(
        document
    )

    validate_document(
        document
    )

    if not document.get(
        "url"
    ):

        raise VectorStorageError(
            "Document URL is required"
        )

    if not document.get(
        "storage_metadata"
    ):

        raise VectorAuthorizationError(
            "Document must originate from "
            "the secure ingestion pipeline"
        )

    url = normalize_source_url(
        document["url"]
    )

    _, current_metadata = reauthorize_source(
        provider,
        url,
        session_id,
    )

    supplied_metadata = document[
        "storage_metadata"
    ]

    if (
        supplied_metadata.get("storage_scope")
        != current_metadata.get("storage_scope")
        or supplied_metadata.get("source_trust")
        != current_metadata.get("source_trust")
    ):

        raise VectorAuthorizationError(
            "Document authorization metadata changed"
        )

    scope = current_metadata.get(
        "storage_scope"
    )

    if scope == "session":

        if session_id is None:

            raise VectorAuthorizationError(
                "Session storage requires authorization"
            )

        # Must be captured before fetching.
        # Do not generate a new approval
        # snapshot at storage time.

        if original_approval is None:

            raise VectorAuthorizationError(
                "Original approval snapshot required"
            )

    elif scope != "shared":

        raise VectorAuthorizationError(
            "Unsupported document storage scope"
        )

    chunks = list(
        chunks
    )

    embeddings = list(
        embeddings
    )

    if (
        not chunks
        or len(chunks) != len(embeddings)
    ):

        raise VectorStorageError(
            "Invalid chunk or embedding count"
        )

    if len(chunks) > 3000:

        raise VectorStorageError(
            "Maximum document chunk count exceeded"
        )

    unique_chunks = []

    unique_embeddings = []

    seen = set()

    for chunk, embedding in zip(
        chunks,
        embeddings,
    ):

        if not valid_chunk_content(
            chunk
        ):

            raise VectorStorageError(
                "Invalid document chunk"
            )

        fingerprint = content_fingerprint(
            chunk
        )

        if fingerprint in seen:

            continue

        vector = validate_embedding(
            embedding
        )

        seen.add(
            fingerprint
        )

        unique_chunks.append(
            chunk
        )

        unique_embeddings.append(
            vector.tolist()
        )

    if sum(
        len(chunk)
        for chunk in unique_chunks
    ) > 2_000_000:

        raise VectorStorageError(
            "Maximum indexed document size exceeded"
        )

    document["url"] = url

    init_db()

    return store_ingested_document(
        provider,
        document,
        unique_chunks,
        unique_embeddings,
        session_id=session_id,
        original_approval=original_approval,
    )


# ============================================================
# Authorized document counting
# ============================================================

def count_provider_chunks(
    provider: str,
    session_id: str | None = None,
    *,
    include_shared: bool = True,
    include_session: bool = True,
) -> int:

    """
    Count usable authorized evidence.

    Unlike a raw database count, this
    excludes malformed embeddings,
    legacy evidence and invalid approvals.
    """

    provider = safe_provider_name(
        provider
    )

    init_db()

    stream = iter_authorized_vectors(
        provider,
        session_id,
        include_shared=include_shared,
        include_session=include_session,
    )

    try:

        return sum(
            1
            for _ in stream
        )

    finally:

        stream.close()


def has_indexed_documents(
    provider: str,
    session_id: str | None = None,
) -> bool:

    provider = safe_provider_name(
        provider
    )

    init_db()

    stream = iter_authorized_vectors(
        provider,
        session_id,
    )

    try:

        return next(
            stream,
            None,
        ) is not None

    finally:

        stream.close()


# ============================================================
# Provider vector statistics
# ============================================================

def get_vector_store_statistics(
    provider: str,
    session_id: str | None = None,
) -> dict:

    provider = safe_provider_name(
        provider
    )

    init_db()

    shared_chunks = 0

    session_chunks = 0

    shared_sources = set()

    session_sources = set()

    diagnostics = {}

    stream = iter_authorized_vectors(
        provider,
        session_id,
        diagnostics=diagnostics,
    )

    try:

        for metadata, _ in stream:

            scope = metadata[
                "storage_scope"
            ]

            if scope == "shared":

                shared_chunks += 1

                shared_sources.add(
                    metadata["source_url"]
                )

            elif scope == "session":

                session_chunks += 1

                session_sources.add(
                    metadata["source_url"]
                )

    finally:

        stream.close()

    return {
        "provider": provider,
        "shared_chunks": shared_chunks,
        "session_chunks": session_chunks,
        "total_chunks": (
            shared_chunks + session_chunks
        ),
        "shared_documents": len(
            shared_sources
        ),
        "session_documents": len(
            session_sources
        ),
        "unique_source_urls": len(
            shared_sources | session_sources
        ),
        "embedding_dimension": EMBEDDING_DIMENSION,
        "similarity_metric": "cosine",
        "session_enabled": session_id is not None,
        "diagnostics": diagnostics,
        "checked_at": utc_now_iso(),
    }


# ============================================================
# Session evidence deletion
# ============================================================

def delete_session_vectors(
    provider: str,
    session_id: str,
    source_url: str | None = None,
) -> int:

    """
    Delete vectors belonging only to
    the specified provider and session.

    This does not revoke source approval.
    Approval revocation belongs to
    domain_registry.py.
    """

    provider = safe_provider_name(
        provider
    )

    validate_session_id(
        session_id
    )

    session_hash = hash_session_id(
        session_id
    )

    if source_url is not None:

        source_url = normalize_source_url(
            source_url
        )

    init_db()

    with SessionLocal() as db:

        try:

            query = db.query(
                SessionDocumentChunk
            ).filter(
                SessionDocumentChunk.provider
                == provider,
                SessionDocumentChunk.session_hash
                == session_hash,
            )

            if source_url is not None:

                query = query.filter(
                    SessionDocumentChunk.source_url
                    == source_url
                )

            deleted = query.delete(
                synchronize_session=False
            )

            db.commit()

            return int(
                deleted
            )

        except Exception:

            db.rollback()

            raise


# ============================================================
# Vector store configuration
# ============================================================

def get_vector_store_health() -> dict:

    """
    Configuration diagnostics only.

    This does not prove database
    availability or security correctness.
    """

    return {
        "status": "configured",
        "database": "SQLite",
        "vector_engine": "NumPy",
        "similarity_metric": "cosine",
        "embedding_model": ACTIVE_MODEL_NAME,
        "embedding_dimension": EMBEDDING_DIMENSION,
        "default_top_k": DEFAULT_TOP_K,
        "maximum_top_k": MAX_TOP_K,
        "maximum_scanned_chunks": MAX_INDEXED_CHUNKS,
        "database_batch_size": DATABASE_BATCH_SIZE,
        "similarity_batch_size": SIMILARITY_BATCH_SIZE,
        "shared_storage": "document_chunks",
        "session_storage": "session_document_chunks",
        "legacy_evidence_policy": "excluded",
        "official_source_revalidation": True,
        "session_approval_join": True,
        "approval_generation_validation": True,
        "expired_evidence_exclusion": True,
        "revoked_evidence_exclusion": True,
        "final_result_revalidation": True,
        "duplicate_detection": True,
        "external_vector_database_required": False,
        "paid_embedding_api_required": False,
        "llm_required": False,
        "checked_at": utc_now_iso(),
    }


# ============================================================
# Safe CLI diagnostics
# ============================================================

if __name__ == "__main__":

    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description=(
            "APM Integrations secure vector store"
        )
    )

    parser.add_argument(
        "provider",
        nargs="?",
    )

    parser.add_argument(
        "--health",
        action="store_true",
    )

    parser.add_argument(
        "--stats",
        action="store_true",
    )

    parser.add_argument(
        "--query",
        type=str,
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=DEFAULT_TOP_K,
    )

    parser.add_argument(
        "--min-score",
        type=float,
        default=DEFAULT_MIN_SCORE,
    )

    args = parser.parse_args()

    try:

        if args.health:

            result = get_vector_store_health()

        elif not args.provider:

            parser.error(
                "Provider name is required"
            )

        elif args.stats:

            result = get_vector_store_statistics(
                args.provider
            )

        elif args.query:

            from app.rag.embeddings import (
                embed_query,
            )

            if len(args.query) > 2000:

                raise VectorValidationError(
                    "Query exceeds maximum length"
                )

            query_embedding = embed_query(
                args.query
            )

            result = similarity_search_with_diagnostics(
                query_embedding=query_embedding,
                provider=args.provider,
                top_k=args.top_k,
                min_score=args.min_score,
                include_session=False,
            )

        else:

            result = get_vector_store_statistics(
                args.provider
            )

        print(
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
                default=str,
            )
        )

    except Exception as exc:

        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error": (
                        str(exc)
                        if isinstance(
                            exc,
                            VectorStoreError,
                        )
                        else "Vector operation failed"
                    ),
                },
                indent=2,
            )
        )

        sys.exit(1)
