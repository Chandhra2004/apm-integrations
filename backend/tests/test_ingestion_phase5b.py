
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import json
import time

import pytest

from app.rag.ingestion import (
    calculate_content_hash,
    calculate_chunks_hash,
    cache_is_fresh,
    valid_cached_embeddings,
    prepare_document_chunks,
    generate_embeddings,
    build_ingestion_summary,
    collect_ingestion_sources,
    reauthorize_source,
    ingest_provider,
    IngestionAuthorizationError,
    IngestionValidationError,
)


URL = "https://example.com/docs/oauth"

DOCUMENT_TEXT = (
    "Create an OAuth application and configure "
    "the redirect URI. Request application scopes "
    "and exchange the authorization code for "
    "an access token. "
) * 50


def make_document():

    return {
        "url": URL,
        "title": "OAuth Documentation",
        "text": DOCUMENT_TEXT,
        "storage_metadata": {
            "storage_scope": "shared",
            "source_trust": "official",
        },
    }


def make_row(
    index=0,
    age_hours=1,
    embedding=None,
):

    if embedding is None:

        embedding = [0.1] * 384

    return SimpleNamespace(
        chunk_index=index,
        content="OAuth documentation",
        embedding=json.dumps(embedding),
        retrieved_at=(
            datetime.now(timezone.utc)
            - timedelta(hours=age_hours)
        ).isoformat(),
    )


def test_content_hash_deterministic():

    assert (
        calculate_content_hash("OAuth")
        == calculate_content_hash("OAuth")
    )


def test_content_hash_changes():

    assert (
        calculate_content_hash("OAuth")
        != calculate_content_hash("OAuth2")
    )


def test_chunk_hash_preserves_order():

    assert (
        calculate_chunks_hash(["a", "b"])
        != calculate_chunks_hash(["b", "a"])
    )


def test_fresh_cache():

    assert cache_is_fresh(
        [make_row(age_hours=1)],
        168,
    )


def test_expired_cache():

    assert not cache_is_fresh(
        [make_row(age_hours=200)],
        168,
    )


def test_empty_cache():

    assert not cache_is_fresh(
        [],
        168,
    )


def test_valid_cached_embeddings():

    assert valid_cached_embeddings([
        make_row(index=0),
        make_row(index=1),
    ])


def test_invalid_embedding_dimension():

    assert not valid_cached_embeddings([
        make_row(
            embedding=[0.1] * 10
        )
    ])


def test_missing_chunk_index():

    assert not valid_cached_embeddings([
        make_row(index=0),
        make_row(index=2),
    ])


def test_non_finite_embedding():

    assert not valid_cached_embeddings([
        make_row(
            embedding=[float("nan")] * 384
        )
    ])


def test_document_chunk_generation():

    chunks = prepare_document_chunks(
        make_document()
    )

    assert chunks

    assert all(
        isinstance(chunk, str)
        for chunk in chunks
    )


def test_duplicate_chunks_removed():

    with patch(
        "app.rag.ingestion.chunk_text",
        return_value=[
            "First chunk",
            "Second chunk",
            "First chunk",
            "",
        ],
    ):

        chunks = prepare_document_chunks(
            make_document()
        )

    assert chunks == [
        "First chunk",
        "Second chunk",
    ]


def test_empty_document_rejected():

    document = make_document()

    document["text"] = ""

    with pytest.raises(
        IngestionValidationError
    ):

        prepare_document_chunks(
            document
        )


def test_missing_trust_metadata():

    document = make_document()

    document.pop(
        "storage_metadata"
    )

    with pytest.raises(
        IngestionValidationError
    ):

        prepare_document_chunks(
            document
        )


def test_local_embedding_generation():

    with patch(
        "app.rag.ingestion.embed_texts",
        return_value=[
            [0.1] * 384,
            [0.2] * 384,
        ],
    ):

        embeddings = generate_embeddings([
            "First chunk",
            "Second chunk",
        ])

    assert len(embeddings) == 2

    assert len(embeddings[0]) == 384

    magnitude = sum(
        value * value
        for value in embeddings[0]
    )

    assert magnitude == pytest.approx(
        1.0
    )


def test_embedding_count_mismatch():

    with patch(
        "app.rag.ingestion.embed_texts",
        return_value=[],
    ):

        with pytest.raises(
            IngestionValidationError
        ):

            generate_embeddings([
                "OAuth documentation"
            ])


def test_invalid_embedding_dimension_generation():

    with patch(
        "app.rag.ingestion.embed_texts",
        return_value=[
            [0.1] * 10
        ],
    ):

        with pytest.raises(
            IngestionValidationError
        ):

            generate_embeddings([
                "OAuth documentation"
            ])


def test_zero_embedding_rejected():

    with patch(
        "app.rag.ingestion.embed_texts",
        return_value=[
            [0.0] * 384
        ],
    ):

        with pytest.raises(
            IngestionValidationError
        ):

            generate_embeddings([
                "OAuth documentation"
            ])


def test_shared_storage_rejects_user_confirmed():

    with patch(
        "app.rag.ingestion.require_authorized_source",
        return_value={},
    ):

        with patch(
            "app.rag.ingestion.get_storage_metadata",
            return_value={
                "storage_scope": "shared",
                "source_trust": "user_confirmed",
            },
        ):

            with pytest.raises(
                IngestionAuthorizationError
            ):

                reauthorize_source(
                    "testapp",
                    URL,
                    None,
                )


def test_session_storage_requires_session():

    with patch(
        "app.rag.ingestion.require_authorized_source",
        return_value={},
    ):

        with patch(
            "app.rag.ingestion.get_storage_metadata",
            return_value={
                "storage_scope": "session",
                "source_trust": "user_confirmed",
            },
        ):

            with pytest.raises(
                IngestionAuthorizationError
            ):

                reauthorize_source(
                    "testapp",
                    URL,
                    None,
                )


def test_expired_session_approval():

    expired = (
        datetime.now(timezone.utc)
        - timedelta(days=1)
    ).isoformat()

    with patch(
        "app.rag.ingestion.require_authorized_source",
        return_value={},
    ):

        with patch(
            "app.rag.ingestion.get_storage_metadata",
            return_value={
                "storage_scope": "session",
                "source_trust": "user_confirmed",
                "session_id": "test-session",
                "source_expires_at": expired,
            },
        ):

            with pytest.raises(
                IngestionAuthorizationError
            ):

                reauthorize_source(
                    "testapp",
                    URL,
                    "test-session",
                )


def test_source_deduplication():

    source = {
        "url": URL,
        "provider": "testapp",
    }

    with patch(
        "app.rag.ingestion.resolve_sources",
        return_value=[
            source,
            source,
            source,
        ],
    ):

        with patch(
            "app.rag.ingestion.require_authorized_source",
            return_value=source,
        ):

            with patch(
                "app.rag.ingestion.get_storage_metadata",
                return_value={
                    "storage_scope": "shared",
                    "source_trust": "official",
                },
            ):

                sources = collect_ingestion_sources(
                    "testapp"
                )

    assert len(sources) == 1


def test_unauthorized_source_excluded():

    with patch(
        "app.rag.ingestion.resolve_sources",
        return_value=[
            {"url": URL}
        ],
    ):

        with patch(
            "app.rag.ingestion.require_authorized_source",
            side_effect=PermissionError(
                "Not authorized"
            ),
        ):

            sources = collect_ingestion_sources(
                "testapp"
            )

    assert sources == []


def test_no_sources_summary():

    summary = build_ingestion_summary(
        "testapp",
        [],
        time.monotonic(),
    )

    assert summary["status"] == "no_sources"

    assert summary["total_chunks"] == 0


def test_partial_ingestion_summary():

    summary = build_ingestion_summary(
        "testapp",
        [
            {
                "status": "success",
                "chunks": 10,
                "new_chunks": 10,
                "storage_scope": "shared",
            },
            {
                "status": "failed",
                "chunks": 0,
                "error": "Network failure",
            },
        ],
        time.monotonic(),
    )

    assert summary["status"] == "partial"

    assert summary["successful_sources"] == 1

    assert summary["failed_sources"] == 1

    assert summary["shared_chunks"] == 10


def test_cached_summary():

    summary = build_ingestion_summary(
        "testapp",
        [
            {
                "status": "cached",
                "chunks": 10,
                "new_chunks": 0,
                "storage_scope": "shared",
            },
        ],
        time.monotonic(),
    )

    assert summary["status"] == "success"

    assert summary["cached_sources"] == 1

    assert summary["new_chunks"] == 0


def test_shared_and_session_counts():

    summary = build_ingestion_summary(
        "testapp",
        [
            {
                "status": "success",
                "chunks": 10,
                "storage_scope": "shared",
            },
            {
                "status": "success",
                "chunks": 5,
                "storage_scope": "session",
            },
        ],
        time.monotonic(),
    )

    assert summary["shared_chunks"] == 10

    assert summary["session_chunks"] == 5

    assert summary["total_chunks"] == 15


def test_all_sources_failed():

    summary = build_ingestion_summary(
        "testapp",
        [
            {
                "status": "failed",
                "chunks": 0,
            },
        ],
        time.monotonic(),
    )

    assert summary["status"] == "failed"


def test_partial_failure_recovery():

    sources = [
        {
            "url": URL,
        },
        {
            "url": "https://example.com/docs/scopes",
        },
    ]

    with patch(
        "app.rag.ingestion.init_db"
    ):

        with patch(
            "app.rag.ingestion.collect_ingestion_sources",
            return_value=sources,
        ):

            with patch(
                "app.rag.ingestion.ingest_source",
                side_effect=[
                    RuntimeError("Fetch failed"),
                    {
                        "status": "success",
                        "chunks": 5,
                        "new_chunks": 5,
                        "storage_scope": "shared",
                    },
                ],
            ):

                summary = ingest_provider(
                    "testapp"
                )

    assert summary["status"] == "partial"

    assert summary["failed_sources"] == 1

    assert summary["successful_sources"] == 1

    assert summary["total_chunks"] == 5
