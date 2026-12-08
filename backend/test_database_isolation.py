
from unittest.mock import patch

from app.database import (

    init_db,

    store_session_document,

    load_session_document_chunks,

    count_session_document_chunks,

    delete_session_document_chunks,

    cleanup_inactive_session_evidence,
)

from app.rag.domain_registry import (

    create_session_id,

    confirm_source,

    revoke_source,
)


PROVIDER = "phase5b isolation test"

URL = "https://example.com/docs/oauth"


def test_database_session_isolation():
    session_a = create_session_id()
    session_b = create_session_id()
    init_db()
    try:
        # Mock DNS for a deterministic local test.
        # This does not fetch real documentation.
        with patch(
            "app.rag.domain_registry."
            "validate_public_hostname",
            return_value=["93.184.216.34"],
        ):
            confirm_source(
                PROVIDER,
                URL,
                session_a,
            )
            document = {
                "url": URL,
                "title": "Synthetic test documentation",
                "content_type": "text/plain",
                "text": (
                    "Synthetic evidence used only "
                    "for database isolation testing."
                ),
            }
            chunks = [
                "Synthetic private evidence for session A.",
                "Second synthetic private evidence chunk.",
            ]
            embeddings = [
                [0.1, 0.2, 0.3],
                [0.4, 0.5, 0.6],
            ]
            result = store_session_document(
                provider=PROVIDER,
                session_id=session_a,
                approved_source_url=URL,
                document=document,
                chunks=chunks,
                embeddings=embeddings,
            )
            assert result["stored_chunks"] == 2
            print(
                "TEST 1: Session evidence storage PASSED"
            )
            evidence_a = load_session_document_chunks(
                PROVIDER,
                session_a,
            )
            assert len(evidence_a) == 2
            assert all(
                item["official"] is False
                for item in evidence_a
            )
            print(
                "TEST 2: Authorized evidence access PASSED"
            )
            evidence_b = load_session_document_chunks(
                PROVIDER,
                session_b,
            )
            assert evidence_b == []
            print(
                "TEST 3: Cross-session isolation PASSED"
            )
            assert all(
                "session_hash" not in item
                for item in evidence_a
            )
            print(
                "TEST 4: Session metadata protection PASSED"
            )
            # Repeated ingestion should replace the
            # previous chunks rather than duplicate them.
            store_session_document(
                provider=PROVIDER,
                session_id=session_a,
                approved_source_url=URL,
                document=document,
                chunks=chunks,
                embeddings=embeddings,
            )
            assert count_session_document_chunks(
                PROVIDER,
                session_a,
            ) == 2
            print(
                "TEST 5: Duplicate prevention PASSED"
            )
            revoke_source(
                PROVIDER,
                URL,
                session_a,
            )
            assert load_session_document_chunks(
                PROVIDER,
                session_a,
            ) == []
            print(
                "TEST 6: Revoked evidence blocked PASSED"
            )
            # Reapproval should not automatically
            # reactivate old stored evidence.
            confirm_source(
                PROVIDER,
                URL,
                session_a,
            )
            assert load_session_document_chunks(
                PROVIDER,
                session_a,
            ) == []
            print(
                "TEST 7: Stale approval evidence blocked PASSED"
            )
            cleanup_inactive_session_evidence()
            print(
                "TEST 8: Inactive evidence cleanup PASSED"
            )
            print("\nALL 8 ISOLATION TESTS PASSED")
    finally:
        delete_session_document_chunks(
            PROVIDER,
            session_a,
        )
        revoke_source(
            PROVIDER,
            URL,
            session_a,
        )


if __name__ == '__main__':
    test_database_session_isolation()
