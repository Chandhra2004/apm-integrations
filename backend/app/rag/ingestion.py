
"""
APM Integrations - Secure Document Ingestion.

Phase 5B:
- Unified source resolution.
- Official and session-confirmed documentation.
- Secure scraper integration.
- Authorization revalidation before storage.
- Separate shared and session evidence.
- Local Sentence Transformer embeddings.
- Document deduplication and cache reuse.
- Atomic document replacement.
- Partial failure recovery.
- Safe CLI diagnostics.

No additional paid services required.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import text as sql_text

from app.database import (
    SessionLocal,
    DocumentChunk,
    SessionDocumentChunk,
    init_db,
)

from app.rag.domain_registry import (
    normalize_provider_name,
    normalize_source_url,
    validate_session_id,
    hash_session_id,
    mark_source_fetched,
)

from app.rag.sources import (
    resolve_sources,
    require_authorized_source,
    get_storage_metadata,
)

from app.rag.scraper import (
    scrape_document,
    ScraperError,
)

from app.rag.chunker import chunk_text

from app.rag.embeddings import embed_texts


logger = logging.getLogger(__name__)


# ============================================================
# Configuration
# ============================================================

DEFAULT_MAX_SOURCES = 8

MAX_SOURCES = 16

DEFAULT_CACHE_MAX_AGE_HOURS = 168

MAX_CACHE_AGE_HOURS = 720

CHUNK_SIZE = 160

CHUNK_OVERLAP = 30

MAX_CHUNKS_PER_DOCUMENT = 3000

EMBEDDING_BATCH_SIZE = 32

EXPECTED_EMBEDDING_DIMENSION = 384

MAX_DOCUMENT_LENGTH = 500_000


# ============================================================
# Exceptions
# ============================================================

class IngestionError(Exception):
    """Base ingestion exception."""


class IngestionAuthorizationError(IngestionError):
    """Source authorization failure."""


class IngestionValidationError(IngestionError):
    """Invalid document or embedding."""


class IngestionStorageError(IngestionError):
    """Database storage failure."""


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

            parsed = parsed.replace(
                tzinfo=timezone.utc
            )

        return parsed.astimezone(
            timezone.utc
        )

    except (TypeError, ValueError):

        return None


def calculate_content_hash(text: str) -> str:

    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


def calculate_chunks_hash(chunks: list[str]) -> str:

    payload = json.dumps(
        chunks,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return calculate_content_hash(
        payload
    )


def elapsed_seconds(started_at: float) -> float:

    return round(
        time.monotonic() - started_at,
        3,
    )


def safe_error_message(exc: Exception) -> str:

    """
    Return safe diagnostics without exposing
    database statements, session tokens,
    credentials or raw HTTP response content.
    """

    if isinstance(exc, ScraperError):

        return str(exc)[:300]

    if isinstance(exc, IngestionError):

        return str(exc)[:300]

    return (
        f"{type(exc).__name__}: "
        "Document processing failed"
    )


# ============================================================
# Input validation
# ============================================================

def validate_ingestion_request(
    provider: str,
    session_id: str | None,
    max_sources: int,
    cache_max_age_hours: int,
) -> str:

    provider = normalize_provider_name(
        provider
    )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    if not 1 <= max_sources <= MAX_SOURCES:

        raise IngestionValidationError(
            f"max_sources must be between "
            f"1 and {MAX_SOURCES}"
        )

    if not (
        1 <= cache_max_age_hours
        <= MAX_CACHE_AGE_HOURS
    ):

        raise IngestionValidationError(
            "Invalid cache age"
        )

    return provider


# ============================================================
# Source resolution adapter
# ============================================================

def collect_ingestion_sources(
    provider: str,
    discovered_urls: list[str] | None = None,
    session_id: str | None = None,
    discovery_result: dict | None = None,
    max_sources: int = DEFAULT_MAX_SOURCES,
) -> list[dict]:

    """
    Resolve registered, discovered and
    session-confirmed documentation.

    Resolver output is never treated as
    final authorization.
    """

    resolved = resolve_sources(
        provider,
        discovered_urls=discovered_urls,
        session_id=session_id,
        discovery_result=discovery_result,
    )

    # Support a structured resolver response
    # or a direct list of source records.

    if isinstance(resolved, dict):

        records = resolved.get(
            "eligible_sources"
        )

        if records is None:

            records = resolved.get(
                "authorized_sources"
            )

        if records is None:

            records = resolved.get(
                "sources"
            )

        if records is None:

            raise IngestionValidationError(
                "Unsupported source resolver response"
            )

    elif isinstance(resolved, list):

        records = resolved

    else:

        raise IngestionValidationError(
            "Invalid source resolver response"
        )

    if not isinstance(records, list):

        raise IngestionValidationError(
            "Source records must be a list"
        )

    accepted = []

    seen = set()

    for record in records:

        if isinstance(record, str):

            url = record

        elif isinstance(record, dict):

            url = (
                record.get("url")
                or record.get("source_url")
            )

        else:

            continue

        if not url:

            continue

        try:

            url = normalize_source_url(
                url
            )

            source = require_authorized_source(
                provider,
                url,
                session_id,
                resolve_dns=False,
            )

            metadata = get_storage_metadata(
                source
            )

        except Exception as exc:

            logger.warning(
                "Source excluded provider=%s error=%s",
                provider,
                type(exc).__name__,
            )

            continue

        scope = metadata.get(
            "storage_scope"
        )

        trust = metadata.get(
            "source_trust"
        )

        if scope == "shared":

            if trust != "official":

                continue

        elif scope == "session":

            if (
                trust != "user_confirmed"
                or session_id is None
            ):

                continue

        else:

            continue

        identity = (
            provider,
            url,
            scope,
        )

        if identity in seen:

            continue

        seen.add(identity)

        accepted.append(source)

        if len(accepted) >= max_sources:

            break

    return accepted


# ============================================================
# Source authorization
# ============================================================

def reauthorize_source(
    provider: str,
    url: str,
    session_id: str | None,
) -> tuple[dict, dict]:

    """
    Revalidate source authorization.

    DNS validation is performed by the
    secure scraper during network access.
    """

    try:

        source = require_authorized_source(
            provider,
            url,
            session_id,
            resolve_dns=False,
        )

        metadata = get_storage_metadata(
            source
        )

    except Exception as exc:

        raise IngestionAuthorizationError(
            "Source authorization is no longer valid"
        ) from exc

    trust = metadata.get(
        "source_trust"
    )

    scope = metadata.get(
        "storage_scope"
    )

    if scope == "shared":

        if trust != "official":

            raise IngestionAuthorizationError(
                "Shared storage requires official evidence"
            )

    elif scope == "session":

        if (
            trust != "user_confirmed"
            or session_id is None
            or metadata.get("session_id") != session_id
        ):

            raise IngestionAuthorizationError(
                "Invalid session source authorization"
            )

        expires_at = parse_datetime(
            metadata.get("source_expires_at")
        )

        if (
            expires_at is None
            or expires_at <= utc_now()
        ):

            raise IngestionAuthorizationError(
                "Source approval has expired"
            )

    else:

        raise IngestionAuthorizationError(
            "Unsupported storage scope"
        )

    return source, metadata


# ============================================================
# Transactional approval validation
# ============================================================

def get_active_approval(
    db,
    provider: str,
    url: str,
    session_id: str,
) -> dict:

    """
    Read the exact active source approval
    using the current database transaction.

    Raw session tokens are never persisted.
    """

    session_hash = hash_session_id(
        session_id
    )

    result = db.execute(
        sql_text(
            """
            SELECT
                id,
                provider,
                source_url,
                hostname,
                session_hash,
                trust_status,
                confirmed_at,
                expires_at,
                active
            FROM approved_sources
            WHERE provider = :provider
              AND source_url = :source_url
              AND session_hash = :session_hash
              AND trust_status = 'user_confirmed'
              AND active = 1
            LIMIT 1
            """
        ),
        {
            "provider": provider,
            "source_url": normalize_source_url(url),
            "session_hash": session_hash,
        },
    ).mappings().first()

    if result is None:

        raise IngestionAuthorizationError(
            "No active approval for this source"
        )

    approval = dict(result)

    expires_at = parse_datetime(
        approval["expires_at"]
    )

    if (
        expires_at is None
        or expires_at <= utc_now()
    ):

        raise IngestionAuthorizationError(
            "Source approval has expired"
        )

    return approval


def approval_identity(
    approval: dict,
) -> tuple:

    return (
        approval["id"],
        approval["provider"],
        approval["source_url"],
        approval["session_hash"],
        approval["confirmed_at"],
        approval["expires_at"],
    )


def capture_approval(
    provider: str,
    url: str,
    session_id: str,
) -> dict:

    with SessionLocal() as db:

        return get_active_approval(
            db,
            provider,
            url,
            session_id,
        )


# ============================================================
# Cache utilities
# ============================================================

def cache_is_fresh(
    rows: list,
    max_age_hours: int,
) -> bool:

    if not rows:

        return False

    cutoff = utc_now() - timedelta(
        hours=max_age_hours
    )

    for row in rows:

        retrieved_at = parse_datetime(
            row.retrieved_at
        )

        if (
            retrieved_at is None
            or retrieved_at < cutoff
            or retrieved_at > utc_now()
        ):

            return False

    return True


def valid_cached_embeddings(
    rows: list,
) -> bool:

    if not rows:

        return False

    indexes = []

    for row in rows:

        indexes.append(
            row.chunk_index
        )

        if not row.content:

            return False

        try:

            vector = json.loads(
                row.embedding
            )

        except (
            TypeError,
            ValueError,
        ):

            return False

        if not isinstance(vector, list):

            return False

        if len(vector) != EXPECTED_EMBEDDING_DIMENSION:

            return False

        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            for value in vector
        ):

            return False

    return indexes == list(
        range(len(rows))
    )


def get_cached_rows(
    db,
    provider: str,
    url: str,
    metadata: dict,
    session_id: str | None,
) -> list:

    scope = metadata[
        "storage_scope"
    ]

    if scope == "shared":

        query = db.query(
            DocumentChunk
        ).filter(
            DocumentChunk.provider == provider,
            DocumentChunk.source_url == url,
            DocumentChunk.is_current.is_(True),
        )

        # Legacy documents without verified
        # trust metadata are not reused.

        trust_column = getattr(
            DocumentChunk,
            "trust_status",
            None,
        )

        if trust_column is None:

            trust_column = getattr(
                DocumentChunk,
                "source_trust",
                None,
            )

        if trust_column is None:

            return []

        query = query.filter(
            trust_column == "official"
        )

        return query.order_by(
            DocumentChunk.chunk_index
        ).all()

    if scope == "session":

        if session_id is None:

            return []

        approval = get_active_approval(
            db,
            provider,
            url,
            session_id,
        )

        return db.query(
            SessionDocumentChunk
        ).filter(
            SessionDocumentChunk.provider == provider,
            SessionDocumentChunk.session_hash
            == approval["session_hash"],
            SessionDocumentChunk.approved_source_id
            == approval["id"],
            SessionDocumentChunk.approved_source_url
            == url,
            SessionDocumentChunk.source_url == url,
            SessionDocumentChunk.approval_confirmed_at
            == approval["confirmed_at"],
            SessionDocumentChunk.trust_status
            == "user_confirmed",
        ).order_by(
            SessionDocumentChunk.chunk_index
        ).all()

    return []


def check_document_cache(
    provider: str,
    url: str,
    session_id: str | None,
    cache_max_age_hours: int,
) -> dict | None:

    _, metadata = reauthorize_source(
        provider,
        url,
        session_id,
    )

    with SessionLocal() as db:

        rows = get_cached_rows(
            db,
            provider,
            url,
            metadata,
            session_id,
        )

        if not cache_is_fresh(
            rows,
            cache_max_age_hours,
        ):

            return None

        if not valid_cached_embeddings(
            rows
        ):

            return None

        return {
            "url": url,
            "title": rows[0].title,
            "status": "cached",
            "chunks": len(rows),
            "new_chunks": 0,
            "cache_hit": True,
            "trust_status": metadata["source_trust"],
            "storage_scope": metadata["storage_scope"],
            "retrieved_at": rows[0].retrieved_at,
        }


# ============================================================
# Document validation
# ============================================================

def validate_document(
    document: dict,
) -> None:

    if not isinstance(document, dict):

        raise IngestionValidationError(
            "Invalid scraper response"
        )

    for field in (
        "url",
        "title",
        "text",
    ):

        if not isinstance(
            document.get(field),
            str,
        ):

            raise IngestionValidationError(
                f"Missing document field: {field}"
            )

    if not document["text"].strip():

        raise IngestionValidationError(
            "Document text is empty"
        )

    if len(document["text"]) > MAX_DOCUMENT_LENGTH:

        raise IngestionValidationError(
            "Document exceeds maximum text length"
        )

    if not isinstance(
        document.get("storage_metadata"),
        dict,
    ):

        raise IngestionValidationError(
            "Missing source trust metadata"
        )


# ============================================================
# Chunk generation
# ============================================================

def prepare_document_chunks(
    document: dict,
) -> list[str]:

    validate_document(
        document
    )

    chunks = chunk_text(
        document["text"],
        chunk_size=CHUNK_SIZE,
        overlap=CHUNK_OVERLAP,
    )

    unique_chunks = []

    seen = set()

    for chunk in chunks:

        if not isinstance(chunk, str):

            continue

        chunk = chunk.strip()

        if not chunk:

            continue

        digest = calculate_content_hash(
            chunk
        )

        if digest in seen:

            continue

        seen.add(digest)

        unique_chunks.append(chunk)

    if not unique_chunks:

        raise IngestionValidationError(
            "No usable document chunks generated"
        )

    if len(unique_chunks) > MAX_CHUNKS_PER_DOCUMENT:

        raise IngestionValidationError(
            "Document exceeds maximum chunk count"
        )

    return unique_chunks


# ============================================================
# Local embedding generation
# ============================================================

def generate_embeddings(
    chunks: list[str],
) -> list[list[float]]:

    embeddings = []

    for start in range(
        0,
        len(chunks),
        EMBEDDING_BATCH_SIZE,
    ):

        batch = chunks[
            start:start + EMBEDDING_BATCH_SIZE
        ]

        vectors = embed_texts(
            batch
        )

        if len(vectors) != len(batch):

            raise IngestionValidationError(
                "Embedding count does not match chunk count"
            )

        for vector in vectors:

            if hasattr(vector, "tolist"):

                vector = vector.tolist()

            values = [
                float(value)
                for value in vector
            ]

            if len(values) != EXPECTED_EMBEDDING_DIMENSION:

                raise IngestionValidationError(
                    "Unexpected embedding dimension"
                )

            if not all(
                math.isfinite(value)
                for value in values
            ):

                raise IngestionValidationError(
                    "Embedding contains invalid values"
                )

            magnitude = math.sqrt(
                sum(
                    value * value
                    for value in values
                )
            )

            if magnitude <= 0:

                raise IngestionValidationError(
                    "Zero-length embedding vector"
                )

            # Preserve normalized vectors for
            # the existing dot-product retrieval.

            normalized = [
                value / magnitude
                for value in values
            ]

            embeddings.append(
                normalized
            )

    if len(embeddings) != len(chunks):

        raise IngestionValidationError(
            "Incomplete embedding generation"
        )

    return embeddings


# ============================================================
# Duplicate document detection
# ============================================================

def find_unchanged_document(
    provider: str,
    url: str,
    chunks: list[str],
    session_id: str | None,
) -> list[list[float]] | None:

    """
    Reuse embeddings if the fetched document
    has exactly the same ordered chunk content.

    Reuse is restricted to the same provider,
    source URL and authorized storage scope.
    """

    _, metadata = reauthorize_source(
        provider,
        url,
        session_id,
    )

    with SessionLocal() as db:

        rows = get_cached_rows(
            db,
            provider,
            url,
            metadata,
            session_id,
        )

        if not valid_cached_embeddings(rows):

            return None

        old_chunks = [
            row.content
            for row in rows
        ]

        if (
            calculate_chunks_hash(old_chunks)
            != calculate_chunks_hash(chunks)
        ):

            return None

        return [
            json.loads(row.embedding)
            for row in rows
        ]


# ============================================================
# ORM metadata compatibility
# ============================================================

def model_column_names(model) -> set[str]:

    return {
        column.name
        for column in model.__table__.columns
    }


def build_shared_chunk(
    provider: str,
    document: dict,
    chunk: str,
    embedding: list[float],
    index: int,
):

    """
    Preserve legacy DocumentChunk fields.

    Add Phase 5B metadata only where the
    corresponding migrated columns exist.
    """

    columns = model_column_names(
        DocumentChunk
    )

    values = {
        "provider": provider,
        "source_url": document["url"],
        "title": document["title"],
        "content": chunk,
        "embedding": json.dumps(
            embedding,
            separators=(",", ":"),
            allow_nan=False,
        ),
        "chunk_index": index,
        "retrieved_at": document["retrieved_at"],
    }

    optional_metadata = {
        "trust_status": "official",
        "source_trust": "official",
        "source_hostname": urlsplit(
            document["url"]
        ).hostname,
        "content_type": document.get(
            "content_type"
        ),
        "source_origin": document[
            "storage_metadata"
        ].get("source_origin"),
        "storage_scope": "shared",
        "publication_eligible": True,
        "content_hash": calculate_content_hash(
            chunk
        ),

        # NEW: Source provenance metadata
        "original_source_url": document.get(
            "requested_url"
        ),
        "verified_at": utc_now_iso(),
    }

    for key, value in optional_metadata.items():

        if key in columns:

            values[key] = value

    if not (
        "trust_status" in columns
        or "source_trust" in columns
    ):

        raise IngestionStorageError(
            "Shared source trust migration is missing"
        )

    return DocumentChunk(
        **values
    )

def build_session_chunk(
    provider: str,
    document: dict,
    chunk: str,
    embedding: list[float],
    index: int,
    approval: dict,
):

    """
    Session documents are stored only in
    SessionDocumentChunk.

    Never store raw session credentials.
    """

    values = {
        "provider": provider,
        "session_hash": approval["session_hash"],
        "approved_source_id": approval["id"],
        "approved_source_url": approval["source_url"],
        "source_url": document["url"],
        "source_hostname": urlsplit(
            document["url"]
        ).hostname,
        "title": document["title"],
        "content": chunk,
        "embedding": json.dumps(
            embedding,
            separators=(",", ":"),
            allow_nan=False,
        ),
        "chunk_index": index,
        "trust_status": "user_confirmed",
        "content_type": document.get(
            "content_type"
        ),
        "retrieved_at": document["retrieved_at"],
        "approval_confirmed_at": approval["confirmed_at"],
        "expires_at": approval["expires_at"],
    }

    columns = model_column_names(
        SessionDocumentChunk
    )

    missing = set(values) - columns

    if missing:

        raise IngestionStorageError(
            "Session document schema is incompatible"
        )

    optional_metadata = {
        "storage_scope": "session",
        "publication_eligible": False,
        "source_trust": "user_confirmed",
        "content_hash": calculate_content_hash(
            chunk
        ),
    }

    for key, value in optional_metadata.items():

        if key in columns:

            values[key] = value

    return SessionDocumentChunk(
        **values
    )


# ============================================================
# Atomic document storage
# ============================================================

def store_ingested_document(
    provider: str,
    document: dict,
    chunks: list[str],
    embeddings: list[list[float]],
    session_id: str | None = None,
    original_approval: dict | None = None,
) -> dict:

    """
    Replace the active document index atomically.

    Shared citation IDs survive replacement and session writes retain their
    existing approval-scoped replacement behavior.

    SQLite BEGIN IMMEDIATE prevents concurrent
    approval changes during the session write.
    """

    if len(chunks) != len(embeddings):

        raise IngestionValidationError(
            "Chunk and embedding counts differ"
        )

    if not chunks:

        raise IngestionValidationError(
            "Cannot store an empty document"
        )

    url = normalize_source_url(
        document["url"]
    )

    requested_url = normalize_source_url(
        document.get(
            "requested_url",
            url,
        )
    )

    _, initial_metadata = reauthorize_source(
        provider,
        requested_url,
        session_id,
    )

    _, final_metadata = reauthorize_source(
        provider,
        url,
        session_id,
    )

    scope = final_metadata[
        "storage_scope"
    ]

    if (
        initial_metadata["storage_scope"] != scope
        or document["storage_metadata"].get(
            "storage_scope"
        ) != scope
    ):

        raise IngestionAuthorizationError(
            "Source storage scope changed"
        )

    if (
        document["storage_metadata"].get(
            "source_trust"
        )
        != final_metadata["source_trust"]
    ):

        raise IngestionAuthorizationError(
            "Source trust changed during ingestion"
        )

    # A redirected session document can depend
    # on several approvals. Until retrieval
    # tracks all dependencies, reject it.

    if (
        scope == "session"
        and requested_url != url
    ):

        raise IngestionAuthorizationError(
            "Confirm the final documentation URL "
            "directly before ingestion"
        )

    document["url"] = url
    document["requested_url"] = requested_url

    document["retrieved_at"] = (
        document.get("retrieved_at")
        or utc_now_iso()
    )

    document["storage_metadata"] = final_metadata

    db = SessionLocal()

    try:

        db.execute(
            sql_text("BEGIN IMMEDIATE")
        )

        if scope == "shared":

            if final_metadata["source_trust"] != "official":

                raise IngestionAuthorizationError(
                    "Non-official shared evidence rejected"
                )

            current_rows = db.query(
                DocumentChunk
            ).filter(
                DocumentChunk.provider == provider,
                DocumentChunk.source_url == url,
                DocumentChunk.is_current.is_(True),
            ).order_by(DocumentChunk.chunk_index).all()

            rows = [
                build_shared_chunk(
                    provider,
                    document,
                    chunk,
                    embedding,
                    index,
                )
                for index, (chunk, embedding)
                in enumerate(
                    zip(chunks, embeddings)
                )
            ]

            if [
                (row.trust_status, row.chunk_index, row.content)
                for row in current_rows
            ] == [
                (row.trust_status, row.chunk_index, row.content)
                for row in rows
            ]:
                # Keep IDs stable and refresh metadata for an identical snapshot.
                for current, fresh in zip(current_rows, rows):
                    current.embedding = fresh.embedding
                    current.title = fresh.title
                    current.retrieved_at = fresh.retrieved_at
                    current.verified_at = fresh.verified_at
                    current.content_type = fresh.content_type
                    current.source_hostname = fresh.source_hostname
                    current.original_source_url = fresh.original_source_url
                rows = current_rows
            else:
                for current in current_rows:
                    current.is_current = False

        elif scope == "session":

            if session_id is None:

                raise IngestionAuthorizationError(
                    "Session identifier is required"
                )

            approval = get_active_approval(
                db,
                provider,
                url,
                session_id,
            )

            if original_approval is None:

                raise IngestionAuthorizationError(
                    "Original approval snapshot is missing"
                )

            if (
                approval_identity(approval)
                != approval_identity(original_approval)
            ):

                raise IngestionAuthorizationError(
                    "Source approval changed during ingestion"
                )

            # Delete only evidence belonging to
            # this exact provider, URL and session.

            db.query(
                SessionDocumentChunk
            ).filter(
                SessionDocumentChunk.provider == provider,
                SessionDocumentChunk.session_hash
                == approval["session_hash"],
                SessionDocumentChunk.approved_source_url
                == url,
            ).delete(
                synchronize_session=False
            )

            rows = [
                build_session_chunk(
                    provider,
                    document,
                    chunk,
                    embedding,
                    index,
                    approval,
                )
                for index, (chunk, embedding)
                in enumerate(
                    zip(chunks, embeddings)
                )
            ]

        else:

            raise IngestionAuthorizationError(
                "Unsupported storage scope"
            )

        db.add_all(
            rows
        )

        db.flush()

        # Check expiry again immediately
        # before committing the transaction.

        if scope == "session":

            get_active_approval(
                db,
                provider,
                url,
                session_id,
            )

        db.commit()

    except IngestionError:

        db.rollback()

        raise

    except Exception as exc:

        db.rollback()

        raise IngestionStorageError(
            "Atomic document storage failed"
        ) from exc

    finally:

        db.close()

    # Update fetch metadata only after
    # the document transaction succeeds.

    if scope == "session":

        try:

            mark_source_fetched(
                provider,
                url,
                session_id,
            )

        except Exception as exc:

            logger.warning(
                "Fetch timestamp update failed "
                "provider=%s error=%s",
                provider,
                type(exc).__name__,
            )

    return {
        "chunks": len(chunks),
        "storage_scope": scope,
        "trust_status": final_metadata["source_trust"],
        "retrieved_at": document["retrieved_at"],
    }


# ============================================================
# Single-source ingestion
# ============================================================

def ingest_source(
    provider: str,
    source: dict | str,
    session_id: str | None = None,
    force_refresh: bool = False,
    cache_max_age_hours: int = (
        DEFAULT_CACHE_MAX_AGE_HOURS
    ),
) -> dict:

    started_at = time.monotonic()

    provider = validate_ingestion_request(
        provider,
        session_id,
        1,
        cache_max_age_hours,
    )

    if isinstance(source, str):

        url = source

    elif isinstance(source, dict):

        url = (
            source.get("url")
            or source.get("source_url")
        )

    else:

        raise IngestionValidationError(
            "Invalid source record"
        )

    if not url:

        raise IngestionValidationError(
            "Source URL is required"
        )

    url = normalize_source_url(
        url
    )

    _, metadata = reauthorize_source(
        provider,
        url,
        session_id,
    )

    original_approval = None

    if metadata["storage_scope"] == "session":

        original_approval = capture_approval(
            provider,
            url,
            session_id,
        )

    # --------------------------------------------------------
    # Step 1: Reuse a fresh authorized cache.
    # --------------------------------------------------------

    if not force_refresh:

        cached = check_document_cache(
            provider,
            url,
            session_id,
            cache_max_age_hours,
        )

        if cached is not None:

            reauthorize_source(
                provider,
                url,
                session_id,
            )

            cached["duration_seconds"] = (
                elapsed_seconds(started_at)
            )

            return cached

    # --------------------------------------------------------
    # Step 2: Secure documentation fetch.
    # --------------------------------------------------------

    document = scrape_document(
        url,
        provider=provider,
        session_id=session_id,
    )

    validate_document(
        document
    )

    final_url = normalize_source_url(
        document["url"]
    )

    _, final_metadata = reauthorize_source(
        provider,
        final_url,
        session_id,
    )

    if (
        metadata["storage_scope"]
        != final_metadata["storage_scope"]
    ):

        raise IngestionAuthorizationError(
            "Document changed storage scope"
        )

    if (
        metadata["storage_scope"] == "session"
        and url != final_url
    ):

        raise IngestionAuthorizationError(
            "Session redirect requires direct "
            "confirmation of the final URL"
        )

    # --------------------------------------------------------
    # Step 3: Generate document chunks.
    # --------------------------------------------------------

    chunks = prepare_document_chunks(
        document
    )

    content_hash = calculate_content_hash(
        document["text"]
    )

    # --------------------------------------------------------
    # Step 4: Reuse embeddings when content is unchanged.
    # --------------------------------------------------------

    embeddings = find_unchanged_document(
        provider,
        final_url,
        chunks,
        session_id,
    )

    embeddings_reused = (
        embeddings is not None
    )

    if embeddings is None:

        embeddings = generate_embeddings(
            chunks
        )

    # --------------------------------------------------------
    # Step 5: Revalidate and store atomically.
    # --------------------------------------------------------

    stored = store_ingested_document(
        provider,
        document,
        chunks,
        embeddings,
        session_id=session_id,
        original_approval=original_approval,
    )

    return {
        "url": final_url,
        "requested_url": url,
        "title": document["title"],
        "status": "success",
        "chunks": stored["chunks"],
        "new_chunks": stored["chunks"],
        "cache_hit": False,
        "embeddings_reused": embeddings_reused,
        "content_hash": content_hash,
        "content_type": document.get("content_type"),
        "trust_status": stored["trust_status"],
        "storage_scope": stored["storage_scope"],
        "retrieved_at": stored["retrieved_at"],
        "publication_eligible": (
            stored["storage_scope"] == "shared"
            and stored["trust_status"] == "official"
        ),
        "duration_seconds": elapsed_seconds(
            started_at
        ),
    }


# ============================================================
# Ingestion summary
# ============================================================

def build_ingestion_summary(
    provider: str,
    results: list[dict],
    started_at: float,
) -> dict:

    successful = [
        result
        for result in results
        if result["status"] == "success"
    ]

    cached = [
        result
        for result in results
        if result["status"] == "cached"
    ]

    failed = [
        result
        for result in results
        if result["status"] == "failed"
    ]

    usable = successful + cached

    if not results:

        status = "no_sources"

    elif not usable:

        status = "failed"

    elif failed:

        status = "partial"

    else:

        status = "success"

    shared_chunks = sum(
        result.get("chunks", 0)
        for result in usable
        if result.get("storage_scope") == "shared"
    )

    session_chunks = sum(
        result.get("chunks", 0)
        for result in usable
        if result.get("storage_scope") == "session"
    )

    total_chunks = (
        shared_chunks + session_chunks
    )

    return {
        "provider": provider,
        "status": status,
        "total_sources": len(results),
        "successful_sources": len(successful),
        "cached_sources": len(cached),
        "failed_sources": len(failed),
        "total_chunks": total_chunks,
        "chunks": total_chunks,
        "new_chunks": sum(
            result.get("new_chunks", 0)
            for result in successful
        ),
        "shared_chunks": shared_chunks,
        "session_chunks": session_chunks,
        "embeddings_reused_sources": sum(
            bool(result.get("embeddings_reused"))
            for result in successful
        ),
        "results": results,
        "errors": [
            {
                "url": result.get("url"),
                "error": result.get("error"),
            }
            for result in failed
        ],
        "duration_seconds": elapsed_seconds(
            started_at
        ),
        "generated_at": utc_now_iso(),
    }


# ============================================================
# Main provider ingestion
# ============================================================

def ingest_provider(
    provider: str,
    discovered_urls: list[str] | None = None,
    *,
    session_id: str | None = None,
    discovery_result: dict | None = None,
    force_refresh: bool = False,
    max_sources: int = DEFAULT_MAX_SOURCES,
    cache_max_age_hours: int = (
        DEFAULT_CACHE_MAX_AGE_HOURS
    ),
) -> dict:

    """
    Main ingestion entry point.

    Legacy usage:

        ingest_provider("slack")

        ingest_provider(
            "github",
            discovered_urls=[...],
        )

    Dynamic official source usage:

        ingest_provider(
            "spotify",
            discovered_urls=[...],
        )

    Session-confirmed source usage:

        ingest_provider(
            "unknownapp",
            session_id=session_id,
        )
    """

    started_at = time.monotonic()

    provider = validate_ingestion_request(
        provider,
        session_id,
        max_sources,
        cache_max_age_hours,
    )

    init_db()

    sources = collect_ingestion_sources(
        provider,
        discovered_urls=discovered_urls,
        session_id=session_id,
        discovery_result=discovery_result,
        max_sources=max_sources,
    )

    results = []

    if not sources:

        return build_ingestion_summary(
            provider,
            results,
            started_at,
        )

    logger.info(
        "Ingestion started provider=%s sources=%s",
        provider,
        len(sources),
    )

    for source in sources:

        source_started_at = time.monotonic()

        url = source.get("url")

        try:

            result = ingest_source(
                provider,
                source,
                session_id=session_id,
                force_refresh=force_refresh,
                cache_max_age_hours=cache_max_age_hours,
            )

        except Exception as exc:

            result = {
                "url": url,
                "status": "failed",
                "chunks": 0,
                "new_chunks": 0,
                "cache_hit": False,
                "error_type": type(exc).__name__,
                "error": safe_error_message(exc),
                "duration_seconds": elapsed_seconds(
                    source_started_at
                ),
            }

            logger.warning(
                "Ingestion failed provider=%s "
                "hostname=%s error=%s",
                provider,
                urlsplit(url or "").hostname,
                type(exc).__name__,
            )

        results.append(
            result
        )

    summary = build_ingestion_summary(
        provider,
        results,
        started_at,
    )

    logger.info(
        "Ingestion finished provider=%s "
        "status=%s chunks=%s duration=%s",
        provider,
        summary["status"],
        summary["total_chunks"],
        summary["duration_seconds"],
    )

    return summary


# ============================================================
# Provider cache statistics
# ============================================================

def get_ingestion_statistics(
    provider: str,
    session_id: str | None = None,
) -> dict:

    """
    Count only evidence currently authorized
    for the requested provider and session.
    """

    provider = normalize_provider_name(
        provider
    )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    init_db()

    shared_documents = 0

    shared_chunks = 0

    session_documents = 0

    session_chunks = 0

    with SessionLocal() as db:

        shared_urls = db.query(
            DocumentChunk.source_url
        ).filter(
            DocumentChunk.provider == provider,
            DocumentChunk.is_current.is_(True),
        ).distinct().all()

        for (url,) in shared_urls:

            try:

                _, metadata = reauthorize_source(
                    provider,
                    url,
                    session_id,
                )

                if metadata["storage_scope"] != "shared":

                    continue

                rows = get_cached_rows(
                    db,
                    provider,
                    url,
                    metadata,
                    session_id,
                )

                if rows:

                    shared_documents += 1

                    shared_chunks += len(rows)

            except IngestionAuthorizationError:

                continue

        if session_id is not None:

            session_urls = db.query(
                SessionDocumentChunk.source_url
            ).filter(
                SessionDocumentChunk.provider == provider,
                SessionDocumentChunk.session_hash
                == hash_session_id(session_id),
            ).distinct().all()

            for (url,) in session_urls:

                try:

                    _, metadata = reauthorize_source(
                        provider,
                        url,
                        session_id,
                    )

                    if metadata["storage_scope"] != "session":

                        continue

                    rows = get_cached_rows(
                        db,
                        provider,
                        url,
                        metadata,
                        session_id,
                    )

                    if rows:

                        session_documents += 1

                        session_chunks += len(rows)

                except IngestionAuthorizationError:

                    continue

    return {
        "provider": provider,
        "shared_documents": shared_documents,
        "shared_chunks": shared_chunks,
        "session_documents": session_documents,
        "session_chunks": session_chunks,
        "total_documents": (
            shared_documents + session_documents
        ),
        "total_chunks": (
            shared_chunks + session_chunks
        ),
        "checked_at": utc_now_iso(),
    }


# ============================================================
# Configuration diagnostics
# ============================================================

def get_ingestion_health() -> dict:

    return {
        "status": "configured",
        "embedding_provider": "local",
        "embedding_model": (
            "sentence-transformers/all-MiniLM-L6-v2"
        ),
        "embedding_dimension": (
            EXPECTED_EMBEDDING_DIMENSION
        ),
        "embedding_batch_size": EMBEDDING_BATCH_SIZE,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
        "default_max_sources": DEFAULT_MAX_SOURCES,
        "maximum_sources": MAX_SOURCES,
        "maximum_chunks_per_document": (
            MAX_CHUNKS_PER_DOCUMENT
        ),
        "cache_max_age_hours": (
            DEFAULT_CACHE_MAX_AGE_HOURS
        ),
        "shared_storage": "document_chunks",
        "session_storage": "session_document_chunks",
        "authorization_revalidation": True,
        "atomic_document_replacement": True,
        "duplicate_chunk_detection": True,
        "embedding_reuse": True,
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
            "APM Integrations secure ingestion"
        )
    )

    parser.add_argument(
        "provider",
        nargs="?",
    )

    parser.add_argument(
        "--url",
        action="append",
        default=[],
        help="Additional documentation URL",
    )

    parser.add_argument(
        "--force-refresh",
        action="store_true",
    )

    parser.add_argument(
        "--max-sources",
        type=int,
        default=DEFAULT_MAX_SOURCES,
    )

    parser.add_argument(
        "--cache-hours",
        type=int,
        default=DEFAULT_CACHE_MAX_AGE_HOURS,
    )

    parser.add_argument(
        "--health",
        action="store_true",
    )

    parser.add_argument(
        "--stats",
        action="store_true",
    )

    args = parser.parse_args()

    try:

        if args.health:

            result = get_ingestion_health()

        elif not args.provider:

            parser.error(
                "Provider name is required"
            )

        elif args.stats:

            result = get_ingestion_statistics(
                args.provider
            )

        else:

            result = ingest_provider(
                args.provider,
                discovered_urls=args.url,
                force_refresh=args.force_refresh,
                max_sources=args.max_sources,
                cache_max_age_hours=args.cache_hours,
            )

        print(
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
                default=str,
            )
        )

        if result.get("status") in {
            "failed",
            "no_sources",
        }:

            sys.exit(1)

    except Exception as exc:

        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error": safe_error_message(exc),
                },
                indent=2,
            )
        )

        sys.exit(1)
