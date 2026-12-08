
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import json

import numpy as np
import pytest

from app.rag.vector_store import (
    EMBEDDING_DIMENSION,
    validate_embedding,
    validate_query_parameters,
    cosine_similarity,
    calculate_batch_similarity,
    content_fingerprint,
    deduplicate_results,
    ranking_key,
    is_expired,
    valid_chunk_content,
    is_shared_source_authorized,
    is_session_source_authorized,
    valid_private_row,
    serialize_private_chunk,
    similarity_search,
    similarity_search_with_diagnostics,
    VectorValidationError,
    VectorAuthorizationError,
)


URL = "https://example.com/docs/oauth"

SESSION = "a" * 43


def make_vector(index=0):

    vector = np.zeros(
        EMBEDDING_DIMENSION,
        dtype=np.float32,
    )

    vector[index] = 1.0

    return vector


def make_candidate(
    identifier=1,
    score=0.8,
    official=True,
    content="OAuth setup documentation",
    url=URL,
):

    scope = (
        "shared"
        if official
        else "session"
    )

    return {
        "id": (
            identifier
            if official
            else f"session:{identifier}"
        ),
        "chunk_id": f"{scope}:{identifier}",
        "provider": "testapp",
        "title": "OAuth documentation",
        "source_url": url,
        "content": content,
        "chunk_index": identifier,
        "retrieved_at": (
            datetime.now(timezone.utc).isoformat()
        ),
        "score": score,
        "official": official,
        "storage_scope": scope,
        "trust_status": (
            "official"
            if official
            else "user_confirmed"
        ),
    }


def test_valid_embedding():

    vector = validate_embedding(
        make_vector()
    )

    assert vector.shape == (384,)

    assert np.linalg.norm(vector) == pytest.approx(
        1.0
    )


def test_embedding_normalization():

    vector = validate_embedding(
        [2.0] * 384
    )

    assert np.linalg.norm(vector) == pytest.approx(
        1.0
    )


def test_json_embedding():

    vector = validate_embedding(
        json.dumps(
            make_vector().tolist()
        )
    )

    assert vector.shape == (384,)


def test_invalid_embedding_dimension():

    with pytest.raises(
        VectorValidationError
    ):

        validate_embedding(
            [1.0, 2.0]
        )


def test_multidimensional_embedding():

    with pytest.raises(
        VectorValidationError
    ):

        validate_embedding(
            np.ones((2, 384))
        )


def test_zero_embedding():

    with pytest.raises(
        VectorValidationError
    ):

        validate_embedding(
            np.zeros(384)
        )


def test_nan_embedding():

    vector = make_vector()

    vector[0] = np.nan

    with pytest.raises(
        VectorValidationError
    ):

        validate_embedding(
            vector
        )


def test_infinite_embedding():

    vector = make_vector()

    vector[0] = np.inf

    with pytest.raises(
        VectorValidationError
    ):

        validate_embedding(
            vector
        )


def test_string_embedding_values():

    with pytest.raises(
        VectorValidationError
    ):

        validate_embedding(
            ["invalid"] * 384
        )


def test_boolean_embedding():

    with pytest.raises(
        VectorValidationError
    ):

        validate_embedding(
            [True] * 384
        )


def test_identical_vector_similarity():

    vector = make_vector()

    assert cosine_similarity(
        vector,
        vector,
    ) == pytest.approx(1.0)


def test_orthogonal_vector_similarity():

    assert cosine_similarity(
        make_vector(0),
        make_vector(1),
    ) == pytest.approx(0.0)


def test_opposite_vector_similarity():

    vector = make_vector()

    assert cosine_similarity(
        vector,
        -vector,
    ) == pytest.approx(-1.0)


def test_batch_similarity():

    scores = calculate_batch_similarity(
        make_vector(0),
        [
            make_vector(0),
            make_vector(1),
            -make_vector(0),
        ],
    )

    assert scores.tolist() == pytest.approx(
        [1.0, 0.0, -1.0]
    )


def test_invalid_top_k():

    with pytest.raises(
        VectorValidationError
    ):

        validate_query_parameters(
            "slack",
            make_vector(),
            0,
            None,
            -1.0,
        )


def test_excessive_top_k():

    with pytest.raises(
        VectorValidationError
    ):

        validate_query_parameters(
            "slack",
            make_vector(),
            101,
            None,
            -1.0,
        )


def test_invalid_similarity_threshold():

    with pytest.raises(
        VectorValidationError
    ):

        validate_query_parameters(
            "slack",
            make_vector(),
            6,
            None,
            1.5,
        )


def test_content_fingerprint():

    assert (
        content_fingerprint("OAuth   setup")
        == content_fingerprint("OAuth setup")
    )


def test_empty_content_rejected():

    assert not valid_chunk_content(
        "   "
    )


def test_null_byte_content_rejected():

    assert not valid_chunk_content(
        "OAuth\x00setup"
    )


def test_expired_timestamp():

    timestamp = (
        datetime.now(timezone.utc)
        - timedelta(days=1)
    ).isoformat()

    assert is_expired(
        timestamp
    )


def test_valid_expiration():

    timestamp = (
        datetime.now(timezone.utc)
        + timedelta(days=1)
    ).isoformat()

    assert not is_expired(
        timestamp
    )


def test_invalid_expiration():

    assert is_expired(
        "invalid"
    )


def test_duplicate_evidence_removed():

    candidates = [
        make_candidate(
            identifier=1,
            score=0.9,
        ),
        make_candidate(
            identifier=2,
            score=0.8,
        ),
    ]

    results = deduplicate_results(
        candidates
    )

    assert len(results) == 1

    assert results[0]["id"] == 1


def test_independent_sources_preserved():

    candidates = [
        make_candidate(
            identifier=1,
            url="https://example.com/docs/oauth",
        ),
        make_candidate(
            identifier=2,
            url="https://example.com/docs/scopes",
        ),
    ]

    results = deduplicate_results(
        candidates
    )

    assert len(results) == 2


def test_official_preferred_on_equal_score():

    candidates = [
        make_candidate(
            identifier=1,
            official=False,
            score=0.8,
        ),
        make_candidate(
            identifier=2,
            official=True,
            score=0.8,
        ),
    ]

    results = sorted(
        candidates,
        key=ranking_key,
    )

    assert results[0]["official"] is True


def test_similarity_remains_primary_ranking():

    candidates = [
        make_candidate(
            identifier=1,
            official=False,
            score=0.95,
        ),
        make_candidate(
            identifier=2,
            official=True,
            score=0.7,
        ),
    ]

    results = sorted(
        candidates,
        key=ranking_key,
    )

    assert results[0]["official"] is False


def test_unofficial_shared_source_rejected():

    with patch(
        "app.rag.vector_store.is_curated_official_source",
        return_value=False,
    ):

        assert not is_shared_source_authorized(
            "testapp",
            URL,
        )


def test_shared_source_requires_official_status():

    with patch(
        "app.rag.vector_store.is_curated_official_source",
        return_value=True,
    ):

        with patch(
            "app.rag.vector_store.get_source_authorization",
            return_value={
                "trust_status": "user_confirmed",
            },
        ):

            assert not is_shared_source_authorized(
                "testapp",
                URL,
                SESSION,
            )


def test_private_source_requires_session():

    assert not is_session_source_authorized(
        "testapp",
        URL,
        None,
    )


def test_expired_private_source_rejected():

    with patch(
        "app.rag.vector_store.get_source_authorization",
        return_value={
            "trust_status": "user_confirmed",
            "expires_at": (
                datetime.now(timezone.utc)
                - timedelta(days=1)
            ).isoformat(),
        },
    ):

        assert not is_session_source_authorized(
            "testapp",
            URL,
            SESSION,
        )


def test_private_only_search_requires_session():

    with pytest.raises(
        VectorAuthorizationError
    ):

        similarity_search(
            make_vector(),
            "testapp",
            include_shared=False,
        )


def test_wrong_session_hash_rejected():

    row = SimpleNamespace(
        provider="testapp",
        session_hash="incorrect-hash",
    )

    assert not valid_private_row(
        row,
        "testapp",
        SESSION,
    )


def test_private_serialization_hides_credentials():

    row = SimpleNamespace(
        id=1,
        provider="testapp",
        title="OAuth documentation",
        source_url=URL,
        content="OAuth setup",
        chunk_index=0,
        retrieved_at="2026-12-08T00:00:00+00:00",
        content_type="text/html",
        source_hostname="example.com",
        expires_at="2027-01-01T00:00:00+00:00",
        session_hash="secret-hash",
        approved_source_id=123,
    )

    result = serialize_private_chunk(
        row
    )

    assert "session_hash" not in result

    assert "session_id" not in result

    assert "approved_source_id" not in result

    assert result["id"] == "session:1"

    assert result["publication_eligible"] is False


def test_empty_vector_search():

    with patch(
        "app.rag.vector_store.init_db"
    ):

        with patch(
            "app.rag.vector_store.iter_authorized_vectors",
            return_value=(
                item
                for item in []
            ),
        ):

            result = similarity_search(
                make_vector(),
                "testapp",
            )

    assert result == []


def test_minimum_similarity_filter():

    candidate = make_candidate()

    def fake_stream(*args, **kwargs):

        yield (
            candidate,
            make_vector(1),
        )

    with patch(
        "app.rag.vector_store.init_db"
    ):

        with patch(
            "app.rag.vector_store.iter_authorized_vectors",
            side_effect=fake_stream,
        ):

            result = similarity_search_with_diagnostics(
                make_vector(0),
                "testapp",
                min_score=0.5,
            )

    assert result["results"] == []

    assert result["diagnostics"][
        "below_minimum_score"
    ] == 1


def test_final_revalidation_called():

    candidate = make_candidate()

    def fake_stream(*args, **kwargs):

        yield (
            candidate,
            make_vector(),
        )

    with patch(
        "app.rag.vector_store.init_db"
    ):

        with patch(
            "app.rag.vector_store.iter_authorized_vectors",
            side_effect=fake_stream,
        ):

            with patch(
                "app.rag.vector_store.revalidate_results",
                return_value=[],
            ) as validator:

                results = similarity_search(
                    make_vector(),
                    "testapp",
                )

    validator.assert_called_once()

    assert results == []
