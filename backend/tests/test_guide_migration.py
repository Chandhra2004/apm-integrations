from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import DocumentChunk
from app.guides.migration import recover_excerpt
from app.rag import ingestion
from app.rag.vector_store import query_shared_chunks


def test_recovery_requires_every_quotation_on_the_cited_page():
    source = {"content": "Configure a redirect URI. Exchange the authorization code."}
    refs = [
        {"quote": "Configure a redirect URI."},
        {"quote": "Exchange the authorization code."},
    ]
    current = "Configure a redirect URI. Next, exchange the authorization code."
    assert recover_excerpt(source, refs, current) == (None, "quotation_missing")
    current = "Configure a redirect URI. Then: Exchange the authorization code."
    assert recover_excerpt(source, refs, current) == (current, "quotation_match")


def test_shared_reingestion_keeps_historical_ids_out_of_the_active_index(monkeypatch):
    engine = create_engine("sqlite://")
    DocumentChunk.__table__.create(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(ingestion, "SessionLocal", sessions)
    metadata = {"storage_scope": "shared", "source_trust": "official"}
    monkeypatch.setattr(ingestion, "reauthorize_source", lambda *args: ({}, metadata))
    document = {
        "url": "https://docs.slack.dev/authentication/installing-with-oauth/",
        "title": "OAuth",
        "storage_metadata": metadata,
    }
    old_content = "Configure the OAuth redirect URI."
    new_content = "Configure the new OAuth redirect URI."

    ingestion.store_ingested_document("slack", document, [old_content], [[0.1]])
    with sessions() as db:
        historical_id = query_shared_chunks(db, "slack").one().id

    ingestion.store_ingested_document("slack", document, [new_content], [[0.2]])
    with sessions() as db:
        historical = db.get(DocumentChunk, historical_id)
        assert historical.content == old_content
        assert historical.trust_status == "official"
        assert historical.is_current is False
        current = query_shared_chunks(db, "slack").one()
        assert current.content == new_content
        current_id = current.id

    ingestion.store_ingested_document("slack", document, [new_content], [[0.2]])
    with sessions() as db:
        assert db.query(DocumentChunk).count() == 2
        assert query_shared_chunks(db, "slack").one().id == current_id
