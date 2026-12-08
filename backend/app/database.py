
"""
APM Integrations database layer.

Responsibilities:
- Preserve existing provider and document storage.
- Integrate the persistent source confirmation registry.
- Store user-confirmed evidence separately.
- Enforce session-scoped evidence access.
- Support source provenance and trust metadata.
- Perform non-destructive SQLite schema migrations.
- Manage database connections and transactions.

No additional paid services are required.
"""

from __future__ import annotations

import json
import logging
import math

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Generator

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
    text,
)

from sqlalchemy.orm import (
    Session,
    declarative_base,
    sessionmaker,
)

from app.config import (
    DATABASE_URL,
    DATABASE_PATH,
)


logger = logging.getLogger(__name__)


# ============================================================
# Database configuration
# ============================================================

SCHEMA_VERSION = 3

SQLITE_TIMEOUT_SECONDS = 30

MAX_DOCUMENT_LENGTH = 2_000_000

MAX_EMBEDDING_DIMENSIONS = 4096

MAX_CHUNKS_PER_DOCUMENT = 5000


DATABASE_PATH.parent.mkdir(
    parents=True,
    exist_ok=True,
)


engine = create_engine(

    DATABASE_URL,

    connect_args={
        "check_same_thread": False,
        "timeout": SQLITE_TIMEOUT_SECONDS,
    },

    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def configure_sqlite(
    dbapi_connection,
    connection_record,
):

    cursor = dbapi_connection.cursor()

    try:

        cursor.execute(
            "PRAGMA foreign_keys = ON"
        )

        cursor.execute(
            "PRAGMA busy_timeout = 30000"
        )

    finally:

        cursor.close()


SessionLocal = sessionmaker(

    autocommit=False,

    autoflush=False,

    bind=engine,

    expire_on_commit=False,
)


Base = declarative_base()


# ============================================================
# Exceptions
# ============================================================

class DatabaseError(Exception):
    """Base database exception."""


class DatabaseMigrationError(DatabaseError):
    """Database schema migration failed."""


class EvidenceAccessError(DatabaseError):
    """Evidence access is not authorized."""


class InvalidEvidenceError(DatabaseError):
    """Invalid evidence payload."""


# ============================================================
# Date utilities
# ============================================================

def utc_now() -> datetime:

    return datetime.now(timezone.utc)


def utc_now_iso() -> str:

    return utc_now().isoformat()


# ============================================================
# Existing provider model
# ============================================================

class Provider(Base):

    __tablename__ = "providers"

    id = Column(

        Integer,

        primary_key=True,

        index=True,
    )

    name = Column(

        String(100),

        unique=True,

        nullable=False,
    )

    category = Column(
        String(100)
    )

    description = Column(
        Text
    )

    documentation_url = Column(
        String(500)
    )


# ============================================================
# Existing shared document chunks
# ============================================================

class DocumentChunk(Base):

    __tablename__ = "document_chunks"

    id = Column(

        Integer,

        primary_key=True,

        index=True,
    )

    provider = Column(

        String(100),

        nullable=False,

        index=True,
    )

    source_url = Column(

        Text,

        nullable=False,
    )

    title = Column(

        Text,

        nullable=False,
    )

    content = Column(

        Text,

        nullable=False,
    )

    embedding = Column(

        Text,

        nullable=False,
    )

    chunk_index = Column(

        Integer,

        nullable=False,
    )

    retrieved_at = Column(

        String(50),

        nullable=False,
    )

    # Phase 5B provenance fields.
    #
    # Existing rows are not automatically promoted
    # to official evidence.

    trust_status = Column(

        String(30),

        nullable=False,

        default="legacy_unverified",

        server_default="legacy_unverified",
    )

    source_hostname = Column(

        String(253),

        nullable=True,
    )

    original_source_url = Column(

        Text,

        nullable=True,
    )

    verified_at = Column(

        String(50),

        nullable=True,
    )

    content_type = Column(

        String(100),

        nullable=True,
    )

    # Past revisions and citation-only excerpts remain addressable by ID.
    is_current = Column(Boolean, nullable=False, default=True, server_default="1")

    __table_args__ = (

        CheckConstraint(

            "trust_status IN "
            "('official', 'legacy_unverified')",

            name="ck_shared_chunk_trust",
        ),

        Index(

            "ix_shared_chunks_provider_trust",

            "provider",

            "trust_status",
        ),
    )


# ============================================================
# Approved source model
# ============================================================

class ApprovedSource(Base):

    """
    ORM mapping for the approved_sources table
    created by Phase 5B File 1.

    domain_registry.py remains responsible for
    creating and managing source decisions.
    """

    __tablename__ = "approved_sources"

    id = Column(

        Integer,

        primary_key=True,

        autoincrement=True,
    )

    provider = Column(

        Text,

        nullable=False,
    )

    source_url = Column(

        Text,

        nullable=False,
    )

    hostname = Column(

        Text,

        nullable=False,
    )

    session_hash = Column(

        Text,

        nullable=False,
    )

    trust_status = Column(

        Text,

        nullable=False,
    )

    title = Column(

        Text,

        nullable=True,
    )

    created_at = Column(

        Text,

        nullable=False,
    )

    confirmed_at = Column(

        Text,

        nullable=False,
    )

    expires_at = Column(

        Text,

        nullable=False,
    )

    last_fetched_at = Column(

        Text,

        nullable=True,
    )

    active = Column(

        Boolean,

        nullable=False,

        default=True,

        server_default="1",
    )

    __table_args__ = (

        UniqueConstraint(

            "provider",

            "source_url",

            "session_hash",

            name="uq_approved_source_session",
        ),

        CheckConstraint(

            "trust_status IN "
            "('user_confirmed', 'rejected')",

            name="ck_approved_source_trust",
        ),
    )


# ============================================================
# Session-scoped document chunks
# ============================================================

class SessionDocumentChunk(Base):

    """
    Private evidence derived from a user-confirmed
    documentation source.

    These records must never be returned by the
    global shared evidence retrieval pipeline.
    """

    __tablename__ = "session_document_chunks"

    id = Column(

        Integer,

        primary_key=True,

        autoincrement=True,
    )

    provider = Column(

        String(100),

        nullable=False,
    )

    session_hash = Column(

        String(64),

        nullable=False,
    )

    approved_source_id = Column(

        Integer,

        ForeignKey(

            "approved_sources.id",

            ondelete="CASCADE",
        ),

        nullable=False,
    )

    # Exact URL explicitly approved by the user.

    approved_source_url = Column(

        Text,

        nullable=False,
    )

    # Final document URL after validated redirects.

    source_url = Column(

        Text,

        nullable=False,
    )

    source_hostname = Column(

        String(253),

        nullable=False,
    )

    title = Column(

        Text,

        nullable=False,
    )

    content = Column(

        Text,

        nullable=False,
    )

    embedding = Column(

        Text,

        nullable=False,
    )

    chunk_index = Column(

        Integer,

        nullable=False,
    )

    trust_status = Column(

        String(30),

        nullable=False,

        default="user_confirmed",

        server_default="user_confirmed",
    )

    content_type = Column(

        String(100),

        nullable=True,
    )

    retrieved_at = Column(

        String(50),

        nullable=False,
    )

    # Snapshot of the approval decision under which
    # this document was fetched.

    approval_confirmed_at = Column(

        String(50),

        nullable=False,
    )

    expires_at = Column(

        String(50),

        nullable=False,
    )

    __table_args__ = (

        UniqueConstraint(

            "approved_source_id",

            "source_url",

            "chunk_index",

            name="uq_session_document_chunk",
        ),

        CheckConstraint(

            "trust_status = 'user_confirmed'",

            name="ck_session_chunk_trust",
        ),

        CheckConstraint(

            "chunk_index >= 0",

            name="ck_session_chunk_index",
        ),

        Index(

            "ix_session_chunks_provider_session",

            "provider",

            "session_hash",
        ),

        Index(

            "ix_session_chunks_expiry",

            "expires_at",
        ),

        Index(

            "ix_session_chunks_approved_source",

            "approved_source_id",
        ),
    )


# ============================================================
# Schema migration history
# ============================================================

class SchemaMigration(Base):

    __tablename__ = "schema_migrations"

    version = Column(

        Integer,

        primary_key=True,
    )

    description = Column(

        Text,

        nullable=False,
    )

    applied_at = Column(

        String(50),

        nullable=False,
    )


# ============================================================
# Database session management
# ============================================================

def get_db() -> Generator[Session, None, None]:

    db = SessionLocal()

    try:

        yield db

    finally:

        db.close()


@contextmanager
def database_session():

    db = SessionLocal()

    try:

        yield db

        db.commit()

    except Exception:

        db.rollback()

        raise

    finally:

        db.close()


# ============================================================
# Non-destructive schema migration
# ============================================================

SHARED_CHUNK_MIGRATIONS = {

    "is_current": "BOOLEAN NOT NULL DEFAULT 1",

    "trust_status": (
        "VARCHAR(30) NOT NULL "
        "DEFAULT 'legacy_unverified'"
    ),

    "source_hostname": (
        "VARCHAR(253)"
    ),

    "original_source_url": (
        "TEXT"
    ),

    "verified_at": (
        "VARCHAR(50)"
    ),

    "content_type": (
        "VARCHAR(100)"
    ),
}


def migrate_shared_document_chunks(
    connection,
) -> list[str]:

    """
    Add missing provenance columns without deleting
    existing document chunks or embeddings.
    """

    existing_columns = {

        column["name"]

        for column in inspect(
            connection
        ).get_columns(
            "document_chunks"
        )
    }

    added_columns = []

    # All identifiers and SQL definitions originate
    # from the fixed developer-controlled dictionary.

    for column_name, definition in (
        SHARED_CHUNK_MIGRATIONS.items()
    ):

        if column_name in existing_columns:

            continue

        connection.execute(

            text(

                f'ALTER TABLE document_chunks '
                f'ADD COLUMN "{column_name}" '
                f'{definition}'
            )
        )

        added_columns.append(
            column_name
        )

        logger.info(

            "Added document_chunks column: %s",

            column_name,
        )

    connection.execute(

        text(
            """
            CREATE INDEX IF NOT EXISTS
            ix_shared_chunks_provider_trust

            ON document_chunks (
                provider,
                trust_status
            )
            """
        )
    )

    return added_columns


def validate_source_registry_schema(
    connection,
):

    required_columns = {

        "id",

        "provider",

        "source_url",

        "hostname",

        "session_hash",

        "trust_status",

        "title",

        "created_at",

        "confirmed_at",

        "expires_at",

        "last_fetched_at",

        "active",
    }

    actual_columns = {

        column["name"]

        for column in inspect(
            connection
        ).get_columns(
            "approved_sources"
        )
    }

    missing = (
        required_columns
        - actual_columns
    )

    if missing:

        raise DatabaseMigrationError(

            "Incompatible approved_sources schema. "
            "Missing columns: "
            + ", ".join(sorted(missing))
        )


def run_schema_migrations() -> dict:

    """
    Idempotent migration.

    Existing rows and primary keys are preserved.
    No DROP TABLE or destructive rebuild is used.
    """

    from app.rag.domain_registry import (
        initialize_domain_registry,
    )

    # File 1 owns approved_sources initialization.

    initialize_domain_registry()

    try:

        with engine.begin() as connection:

            # Explicit transaction protects the
            # schema migration and version record.

            connection.exec_driver_sql(
                "BEGIN IMMEDIATE"
            )

            Provider.__table__.create(

                connection,

                checkfirst=True,
            )

            DocumentChunk.__table__.create(

                connection,

                checkfirst=True,
            )

            SchemaMigration.__table__.create(

                connection,

                checkfirst=True,
            )

            validate_source_registry_schema(
                connection
            )

            added_columns = (
                migrate_shared_document_chunks(
                    connection
                )
            )

            SessionDocumentChunk.__table__.create(

                connection,

                checkfirst=True,
            )

            connection.execute(

                text(
                    """
                    INSERT OR IGNORE INTO
                    schema_migrations (
                        version,
                        description,
                        applied_at
                    )

                    VALUES (
                        :version,
                        :description,
                        :applied_at
                    )
                    """
                ),

                {

                    "version": SCHEMA_VERSION,

                    "description": (
                        "Preserve shared evidence IDs across document revisions"
                    ),

                    "applied_at": utc_now_iso(),
                },
            )

        return {

            "status": "success",

            "schema_version": SCHEMA_VERSION,

            "added_columns": added_columns,

            "existing_data_preserved": True,
        }

    except Exception as exc:

        logger.exception(
            "Database schema migration failed"
        )

        raise DatabaseMigrationError(

            "Unable to initialize database schema"

        ) from exc


def init_db():

    """
    Preserve the original initialization interface.

    Existing FastAPI, MCP and ingestion modules
    can continue calling init_db().
    """

    result = run_schema_migrations()

    logger.info(

        "Database initialized: schema version %s",

        result["schema_version"],
    )


# ============================================================
# Evidence payload validation
# ============================================================

def validate_embedding(
    embedding,
) -> str:

    if hasattr(
        embedding,
        "tolist",
    ):

        embedding = embedding.tolist()

    if isinstance(
        embedding,
        str,
    ):

        try:

            embedding = json.loads(
                embedding
            )

        except json.JSONDecodeError as exc:

            raise InvalidEvidenceError(
                "Invalid embedding JSON"
            ) from exc

    if not isinstance(
        embedding,
        (list, tuple),
    ):

        raise InvalidEvidenceError(
            "Embedding must be a numeric vector"
        )

    if not (
        1
        <= len(embedding)
        <= MAX_EMBEDDING_DIMENSIONS
    ):

        raise InvalidEvidenceError(
            "Invalid embedding dimensions"
        )

    vector = []

    for value in embedding:

        if (
            isinstance(value, bool)
            or not isinstance(
                value,
                (int, float),
            )
        ):

            raise InvalidEvidenceError(
                "Embedding contains non-numeric values"
            )

        number = float(value)

        if not math.isfinite(number):

            raise InvalidEvidenceError(
                "Embedding contains non-finite values"
            )

        vector.append(number)

    return json.dumps(

        vector,

        allow_nan=False,

        separators=(",", ":"),
    )


def validate_chunk_content(
    content: str,
) -> str:

    if not isinstance(
        content,
        str,
    ):

        raise InvalidEvidenceError(
            "Chunk content must be text"
        )

    content = content.strip()

    if not content:

        raise InvalidEvidenceError(
            "Empty document chunk"
        )

    if len(content) > MAX_DOCUMENT_LENGTH:

        raise InvalidEvidenceError(
            "Document chunk exceeds size limit"
        )

    if "\x00" in content:

        raise InvalidEvidenceError(
            "Binary content is not allowed"
        )

    return content


# ============================================================
# Active source approval lookup
# ============================================================

def get_active_source_approval(

    db: Session,

    provider: str,

    source_url: str,

    session_id: str,
) -> ApprovedSource | None:

    from app.rag.domain_registry import (

        normalize_provider_name,

        normalize_source_url,

        hash_session_id,
    )

    provider = normalize_provider_name(
        provider
    )

    source_url = normalize_source_url(
        source_url
    )

    session_hash = hash_session_id(
        session_id
    )

    now = utc_now_iso()

    return (

        db.query(ApprovedSource)

        .filter(

            ApprovedSource.provider
            == provider,

            ApprovedSource.source_url
            == source_url,

            ApprovedSource.session_hash
            == session_hash,

            ApprovedSource.trust_status
            == "user_confirmed",

            ApprovedSource.active.is_(True),

            ApprovedSource.expires_at > now,
        )

        .one_or_none()
    )


# ============================================================
# Session document storage
# ============================================================

def store_session_document(

    provider: str,

    session_id: str,

    approved_source_url: str,

    document: dict,

    chunks: list[str],

    embeddings,
) -> dict:

    """
    Store evidence from a user-confirmed source.

    The document must originate from the trusted
    server-side scraper, never directly from a
    client-supplied document payload.
    """

    from app.rag.domain_registry import (

        normalize_provider_name,

        normalize_source_url,

        hash_session_id,

        authorize_source_fetch,
    )

    from urllib.parse import urlsplit

    provider = normalize_provider_name(
        provider
    )

    session_hash = hash_session_id(
        session_id
    )

    approved_source_url = normalize_source_url(
        approved_source_url
    )

    if not isinstance(document, dict):

        raise InvalidEvidenceError(
            "Document must be a dictionary"
        )

    final_url = normalize_source_url(

        document.get("url", "")
    )

    title = str(

        document.get("title")
        or final_url

    )[:500]

    content_type = document.get(
        "content_type"
    )

    if content_type is not None:

        content_type = str(
            content_type
        )[:100]

    if not chunks:

        raise InvalidEvidenceError(
            "No document chunks supplied"
        )

    if len(chunks) > MAX_CHUNKS_PER_DOCUMENT:

        raise InvalidEvidenceError(
            "Too many document chunks"
        )

    if len(chunks) != len(embeddings):

        raise InvalidEvidenceError(
            "Chunk and embedding counts differ"
        )

    # Recheck authorization for the original and
    # final URL before storing evidence.

    authorize_source_fetch(

        provider,

        approved_source_url,

        session_id,
    )

    authorize_source_fetch(

        provider,

        final_url,

        session_id,
    )

    validated_chunks = [

        validate_chunk_content(chunk)

        for chunk in chunks
    ]

    validated_embeddings = [

        validate_embedding(embedding)

        for embedding in embeddings
    ]

    if sum(
        len(chunk)
        for chunk in validated_chunks
    ) > MAX_DOCUMENT_LENGTH:

        raise InvalidEvidenceError(
            "Combined document chunks exceed size limit"
        )

    now = utc_now_iso()

    with database_session() as db:

        # Serialize the approval check and document
        # replacement against concurrent revocation.

        db.connection().exec_driver_sql(
            "BEGIN IMMEDIATE"
        )

        approval = get_active_source_approval(

            db,

            provider,

            approved_source_url,

            session_id,
        )

        if approval is None:

            raise EvidenceAccessError(
                "Source approval is missing or expired"
            )

        # A redirect to another user-confirmed URL
        # must have its own current approval.

        final_approval = None

        if final_url != approved_source_url:

            final_approval = (
                get_active_source_approval(

                    db,

                    provider,

                    final_url,

                    session_id,
                )
            )

            if final_approval is None:

                raise EvidenceAccessError(

                    "Redirected private source requires "
                    "its own active approval"
                )

        # Store against the final URL approval
        # when the requested URL redirected.

        effective_approval = (

            final_approval
            or approval
        )

        approval_id = effective_approval.id

        expires_at = min(

            approval.expires_at,

            effective_approval.expires_at,
        )

        db.query(

            SessionDocumentChunk

        ).filter(

            SessionDocumentChunk.provider
            == provider,

            SessionDocumentChunk.session_hash
            == session_hash,

            SessionDocumentChunk.approved_source_id
            == approval_id,

            SessionDocumentChunk.source_url
            == final_url,

        ).delete(

            synchronize_session=False
        )

        rows = []

        for index, (
            content,
            embedding,
        ) in enumerate(

            zip(

                validated_chunks,

                validated_embeddings,
            )
        ):

            rows.append(

                SessionDocumentChunk(

                    provider=provider,

                    session_hash=session_hash,

                    approved_source_id=approval_id,

                    approved_source_url=(
                        effective_approval.source_url
                    ),

                    source_url=final_url,

                    source_hostname=(
                        urlsplit(final_url).hostname
                    ),

                    title=title,

                    content=content,

                    embedding=embedding,

                    chunk_index=index,

                    trust_status="user_confirmed",

                    content_type=content_type,

                    retrieved_at=now,

                    approval_confirmed_at=(
                        effective_approval.confirmed_at
                    ),

                    expires_at=expires_at,
                )
            )

        db.add_all(rows)

        effective_approval.last_fetched_at = now

        db.flush()

    return {

        "status": "success",

        "provider": provider,

        "source_url": final_url,

        "stored_chunks": len(rows),

        "trust_status": "user_confirmed",

        "storage_scope": "session",

        "expires_at": expires_at,
    }


# ============================================================
# Authorized session evidence query
# ============================================================

def query_session_document_chunks(

    db: Session,

    provider: str,

    session_id: str,
):

    """
    Return a query containing only currently
    authorized session evidence.

    Approval revocation, rejection, expiration
    and replacement invalidate stored evidence.
    """

    from app.rag.domain_registry import (

        normalize_provider_name,

        hash_session_id,
    )

    provider = normalize_provider_name(
        provider
    )

    session_hash = hash_session_id(
        session_id
    )

    now = utc_now_iso()

    return (

        db.query(SessionDocumentChunk)

        .join(

            ApprovedSource,

            SessionDocumentChunk.approved_source_id
            == ApprovedSource.id,
        )

        .filter(

            SessionDocumentChunk.provider
            == provider,

            SessionDocumentChunk.session_hash
            == session_hash,

            SessionDocumentChunk.trust_status
            == "user_confirmed",

            SessionDocumentChunk.expires_at > now,

            ApprovedSource.provider
            == provider,

            ApprovedSource.session_hash
            == session_hash,

            ApprovedSource.source_url
            == SessionDocumentChunk.approved_source_url,

            ApprovedSource.trust_status
            == "user_confirmed",

            ApprovedSource.active.is_(True),

            ApprovedSource.expires_at > now,

            ApprovedSource.confirmed_at
            == SessionDocumentChunk.approval_confirmed_at,
        )
    )


# ============================================================
# Session evidence serialization
# ============================================================

def serialize_session_chunk(

    chunk: SessionDocumentChunk,

    *,
    include_embedding: bool = False,
) -> dict:

    result = {

        # Namespaced identifier prevents collisions
        # with existing shared chunk IDs.

        "id": f"session:{chunk.id}",

        "provider": chunk.provider,

        "source_url": chunk.source_url,

        "title": chunk.title,

        "content": chunk.content,

        "chunk_index": chunk.chunk_index,

        "retrieved_at": chunk.retrieved_at,

        "trust_status": chunk.trust_status,

        "storage_scope": "session",

        "official": False,

        "expires_at": chunk.expires_at,

        "content_type": chunk.content_type,
    }

    if include_embedding:

        result["embedding"] = json.loads(

            chunk.embedding
        )

    # Session hashes and internal approval IDs
    # are deliberately excluded.

    return result


def load_session_document_chunks(

    provider: str,

    session_id: str,

    *,
    include_embedding: bool = False,
) -> list[dict]:

    with SessionLocal() as db:

        rows = (

            query_session_document_chunks(

                db,

                provider,

                session_id,
            )

            .order_by(

                SessionDocumentChunk.id
            )

            .all()
        )

        return [

            serialize_session_chunk(

                row,

                include_embedding=include_embedding,
            )

            for row in rows
        ]


def count_session_document_chunks(

    provider: str,

    session_id: str,
) -> int:

    with SessionLocal() as db:

        return query_session_document_chunks(

            db,

            provider,

            session_id,

        ).count()


# ============================================================
# Shared evidence provenance
# ============================================================

def mark_shared_source_official(

    provider: str,

    source_url: str,

    *,
    original_source_url: str | None = None,

    content_type: str | None = None,
) -> int:

    """
    Attach provenance to successfully scraped and
    indexed official documentation.

    Call only from the trusted ingestion pipeline
    after successful document fetching.
    """

    from urllib.parse import urlsplit

    from app.rag.domain_registry import (

        normalize_provider_name,

        normalize_source_url,

        is_curated_official_source,
    )

    provider = normalize_provider_name(
        provider
    )

    source_url = normalize_source_url(
        source_url
    )

    original_source_url = normalize_source_url(

        original_source_url
        or source_url
    )

    if not is_curated_official_source(

        provider,

        source_url,
    ):

        raise EvidenceAccessError(
            "Source does not match official policy"
        )

    if not is_curated_official_source(

        provider,

        original_source_url,
    ):

        raise EvidenceAccessError(
            "Original source is not official"
        )

    with database_session() as db:

        updated = (

            db.query(DocumentChunk)

            .filter(

                DocumentChunk.provider
                == provider,

                DocumentChunk.source_url
                == source_url,

                DocumentChunk.is_current.is_(True),
            )

            .update(

                {

                    DocumentChunk.trust_status:
                        "official",

                    DocumentChunk.source_hostname:
                        urlsplit(source_url).hostname,

                    DocumentChunk.original_source_url:
                        original_source_url,

                    DocumentChunk.verified_at:
                        utc_now_iso(),

                    DocumentChunk.content_type:
                        content_type,
                },

                synchronize_session=False,
            )
        )

    return updated


def count_shared_document_chunks(

    provider: str,

    *,
    official_only: bool = False,
) -> int:

    from app.rag.domain_registry import (
        normalize_provider_name,
    )

    provider = normalize_provider_name(
        provider
    )

    with SessionLocal() as db:

        query = (

            db.query(DocumentChunk)

            .filter(

                DocumentChunk.provider
                == provider,
                DocumentChunk.is_current.is_(True),
            )
        )

        if official_only:

            query = query.filter(

                DocumentChunk.trust_status
                == "official"
            )

        return query.count()


# ============================================================
# Session evidence deletion
# ============================================================

def delete_session_document_chunks(

    provider: str,

    session_id: str,

    source_url: str | None = None,
) -> int:

    from app.rag.domain_registry import (

        normalize_provider_name,

        normalize_source_url,

        hash_session_id,
    )

    provider = normalize_provider_name(
        provider
    )

    session_hash = hash_session_id(
        session_id
    )

    with database_session() as db:

        query = (

            db.query(SessionDocumentChunk)

            .filter(

                SessionDocumentChunk.provider
                == provider,

                SessionDocumentChunk.session_hash
                == session_hash,
            )
        )

        if source_url is not None:

            source_url = normalize_source_url(
                source_url
            )

            query = query.filter(

                SessionDocumentChunk.source_url
                == source_url
            )

        deleted = query.delete(

            synchronize_session=False
        )

    return deleted


# ============================================================
# Expired and revoked evidence cleanup
# ============================================================

def cleanup_inactive_session_evidence() -> dict:

    now = utc_now_iso()

    with engine.begin() as connection:

        result = connection.execute(

            text(
                """
                DELETE FROM session_document_chunks

                WHERE expires_at <= :now

                OR NOT EXISTS (

                    SELECT 1

                    FROM approved_sources AS source

                    WHERE source.id =
                        session_document_chunks
                        .approved_source_id

                    AND source.provider =
                        session_document_chunks
                        .provider

                    AND source.session_hash =
                        session_document_chunks
                        .session_hash

                    AND source.source_url =
                        session_document_chunks
                        .approved_source_url

                    AND source.active = 1

                    AND source.trust_status =
                        'user_confirmed'

                    AND source.expires_at > :now

                    AND source.confirmed_at =
                        session_document_chunks
                        .approval_confirmed_at
                )
                """
            ),

            {"now": now},
        )

        deleted = result.rowcount

    return {

        "status": "success",

        "deleted_chunks": deleted,

        "cleaned_at": now,
    }


# ============================================================
# Database statistics
# ============================================================

def get_database_statistics() -> dict:

    with SessionLocal() as db:

        shared_chunks = (

            db.query(DocumentChunk)

            .count()
        )

        official_chunks = (

            db.query(DocumentChunk)

            .filter(

                DocumentChunk.trust_status
                == "official"
            )

            .count()
        )

        legacy_chunks = (

            db.query(DocumentChunk)

            .filter(

                DocumentChunk.trust_status
                == "legacy_unverified"
            )

            .count()
        )

        return {

            "schema_version": SCHEMA_VERSION,

            "providers": (

                db.query(Provider).count()
            ),

            "shared_document_chunks":
                shared_chunks,

            "official_document_chunks":
                official_chunks,

            "legacy_document_chunks":
                legacy_chunks,

            "session_document_chunks": (

                db.query(
                    SessionDocumentChunk
                ).count()
            ),

            "source_decisions": (

                db.query(
                    ApprovedSource
                ).count()
            ),

            "checked_at": utc_now_iso(),
        }


# ============================================================
# Database health
# ============================================================

def check_database_health() -> dict:

    required_tables = {

        "providers",

        "document_chunks",

        "approved_sources",

        "session_document_chunks",

        "schema_migrations",
    }

    with engine.connect() as connection:

        connection.execute(
            text("SELECT 1")
        )

        actual_tables = set(

            inspect(
                connection
            ).get_table_names()
        )

        missing_tables = (

            required_tables
            - actual_tables
        )

        foreign_keys = connection.execute(

            text(
                "PRAGMA foreign_keys"
            )

        ).scalar()

        version = None

        if "schema_migrations" in actual_tables:

            version = connection.execute(

                text(
                    """
                    SELECT MAX(version)
                    FROM schema_migrations
                    """
                )

            ).scalar()

    healthy = (

        not missing_tables

        and foreign_keys == 1

        and version == SCHEMA_VERSION
    )

    return {

        "status": (

            "healthy"
            if healthy
            else "degraded"
        ),

        "database": "sqlite",

        "schema_version": version,

        "foreign_keys_enabled":
            foreign_keys == 1,

        "missing_tables":
            sorted(missing_tables),

        "checked_at": utc_now_iso(),
    }


# ============================================================
# Command-line diagnostics
# ============================================================

if __name__ == "__main__":

    import argparse

    parser = argparse.ArgumentParser(

        description=(
            "APM Integrations database management"
        )
    )

    parser.add_argument(

        "command",

        choices=[

            "init",

            "migrate",

            "health",

            "statistics",

            "cleanup",
        ],
    )

    args = parser.parse_args()

    if args.command in {

        "init",

        "migrate",
    }:

        result = run_schema_migrations()

    elif args.command == "health":

        result = check_database_health()

    elif args.command == "statistics":

        result = get_database_statistics()

    elif args.command == "cleanup":

        result = cleanup_inactive_session_evidence()

    print(

        json.dumps(

            result,

            indent=2,

            ensure_ascii=False,
        )
    )
