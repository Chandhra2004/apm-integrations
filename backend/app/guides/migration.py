"""Revalidate historical guide citations against current official documentation."""

import argparse
import json
import os
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.agents.evidence import normalize_text, quote_matches, source_content
from app.database import DatabaseError, DocumentChunk, database_session, init_db
from app.guides.registry import get_research_provider_name, list_prebuilt_providers
from app.guides.repository import (
    WRITE_LOCK,
    GuideRepositoryError,
    get_guide_path,
    load_guide,
    save_guide,
    validate_guide,
)
from app.rag.domain_registry import is_curated_official_source, normalize_source_url
from app.rag.ingestion import build_shared_chunk
from app.rag.scraper import ScraperError, ScraperHTTPError, authorize_source, scrape_document
from app.rag.vector_store import serialize_shared_chunk
from app.services.research_service import (
    ResearchServiceError,
    validate_publication_report,
    validate_report_citations,
)


MAX_CITATION_EXCERPT = 12_000


def citations(value):
    """Collect references in research claims and nested assessment sections."""
    if isinstance(value, dict):
        if "source_id" in value and "quote" in value:
            yield value
        for child in value.values():
            yield from citations(child)
    elif isinstance(value, list):
        for child in value:
            yield from citations(child)


def recover_excerpt(historical_source, references, current_text):
    """Use the cited page and the same deterministic normalization as publication."""
    historical_text = normalize_text(source_content(historical_source))
    if historical_text and historical_text in current_text:
        if all(quote_matches(ref["quote"], {"content": historical_text}) for ref in references):
            return historical_text, "document_match"

    if not references:
        return None, "unused_source"

    spans = []
    for reference in references:
        quote = normalize_text(reference["quote"])
        position = current_text.find(quote)
        if position < 0 or not quote_matches(reference["quote"], {"content": current_text}):
            return None, "quotation_missing"
        spans.append((position, position + len(quote)))

    start = min(begin for begin, _ in spans)
    end = max(finish for _, finish in spans)
    if end - start > MAX_CITATION_EXCERPT:
        return None, "quotations_too_far_apart"
    return current_text[start:end], "quotation_match"


def fetch_official_document(provider, requested_url):
    if not is_curated_official_source(provider, requested_url):
        raise ValueError("Historical URL is outside the current official source policy")
    try:
        # The historical guides cite HTML extraction. Some providers serve
        # Markdown for the default Accept header, changing the quoted text.
        document = scrape_document(requested_url, provider=provider, prefer_html=True)
    except ScraperHTTPError as exc:
        if exc.status_code != 406:
            raise
        document = scrape_document(requested_url, provider=provider)
    metadata = document["storage_metadata"]
    if (
        document["requested_url"] != requested_url
        or document["publication_eligible"] is not True
        or document["official"] is not True
        or metadata["storage_scope"] != "shared"
        or metadata["source_trust"] != "official"
        or not is_curated_official_source(provider, document["url"])
    ):
        raise ValueError("Scraped document is outside the current publication policy")
    return document, normalize_text(document["text"])


def prepare_guide(provider, payload):
    report = payload["report"]
    validate_report_citations(report)
    refs_by_id = defaultdict(list)
    supported_claims = [claim for claim in report["claims"] if claim["status"] == "SUPPORTED"]
    for reference in citations([supported_claims, payload["assessment"]]):
        refs_by_id[reference["source_id"]].append(reference)

    sources = {source["source_id"]: source for source in report["sources"]}
    if refs_by_id.keys() - sources.keys():
        raise ValueError("Guide contains an unknown citation source ID")

    urls = {normalize_source_url(source["source_url"]) for source in sources.values()}
    documents = {}
    failures = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {url: pool.submit(fetch_official_document, provider, url) for url in sorted(urls)}
        for url, future in pending.items():
            try:
                documents[url] = future.result()
            except (ScraperError, ValueError) as exc:
                failures[url] = f"{type(exc).__name__}: {exc}"

    # Unverified claims keep their status and wording. Remove any optional
    # quotation that fails current validation rather than publishing it.
    removed_references = 0
    for claim in report["claims"]:
        if claim["status"] == "SUPPORTED" or not claim.get("evidence"):
            continue
        kept = []
        for reference in claim["evidence"]:
            source = sources.get(reference["source_id"])
            current = documents.get(normalize_source_url(source["source_url"])) if source else None
            if current and quote_matches(reference["quote"], {"content": current[1]}):
                kept.append(reference)
                refs_by_id[reference["source_id"]].append(reference)
            else:
                removed_references += 1
        claim["evidence"] = kept

    prepared = {}
    blockers = {}
    results = {}
    for source_id, source in sources.items():
        url = normalize_source_url(source["source_url"])
        references = refs_by_id[source_id]
        if any(
            "source_url" in ref and normalize_source_url(ref["source_url"]) != url
            for ref in references
        ):
            content, method = None, "invalid_historical_citation"
        elif url in failures:
            content, method = None, failures[url]
        else:
            document, current_text = documents[url]
            content, method = recover_excerpt(source, references, current_text)

        results[source_id] = method
        if content is None:
            if references:
                blockers[source_id] = {"url": url, "reason": method}
            continue

        row = build_shared_chunk(provider, document, content, [], len(prepared))
        row.is_current = False
        prepared[source_id] = row
        for reference in references:
            if "source_url" in reference:
                reference["source_url"] = row.source_url

    return prepared, results, blockers, removed_references


def set_publication_sources(payload, rows):
    report = payload["report"]
    report["sources"] = [
        {"source_id": source_id, **serialize_shared_chunk(row)}
        for source_id, row in rows.items()
    ]
    report["publication_safe"] = True
    report["publication_eligible"] = True
    report["contains_session_evidence"] = False
    payload["metadata"]["source_count"] = len({row.source_url for row in rows.values()})
    validate_publication_report(report, require_eligible=True)
    validate_guide(payload)


def persist_citation_rows(provider, rows):
    init_db()
    with database_session() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        for source_id, row in rows.items():
            for url in {row.source_url, row.original_source_url}:
                source = authorize_source(provider, url)
                if source["storage_scope"] != "shared" or not source["publication_eligible"]:
                    raise ValueError("Source policy changed before evidence storage")

            # Reuse an already verified snapshot on retry. Legacy rows remain intact.
            existing = db.query(DocumentChunk).filter_by(
                provider=provider,
                source_url=row.source_url,
                original_source_url=row.original_source_url,
                trust_status="official",
                content=row.content,
                is_current=False,
            ).filter(DocumentChunk.verified_at.is_not(None)).order_by(DocumentChunk.id).first()
            if existing is None:
                db.add(row)
            else:
                rows[source_id] = existing

        db.flush()
        # Keep the ORM fields available after the transaction closes.
        for row in set(rows.values()):
            db.expunge(row)


def backup_guide(path, original):
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=f"{path.stem}.", suffix=".json.bak", dir=path.parent, delete=False
    ) as backup:
        backup.write(original)
        backup.flush()
        os.fsync(backup.fileno())
        return Path(backup.name)


def migrate_guide(provider, *, apply=False):
    path = get_guide_path(provider)
    original = path.read_bytes()
    payload = load_guide(provider).model_dump(mode="json")
    provider = payload["metadata"]["provider"]
    research_provider = get_research_provider_name(provider)
    report = payload["report"]
    if report.get("publication_safe") is True:
        validate_publication_report(report, require_eligible=True)
        return {"provider": provider, "status": "already_publication_safe"}
    if report.get("contains_session_evidence") or report.get("unconfirmed_candidates"):
        raise ValueError("Historical guide contains session or unconfirmed evidence")
    if any(source.get("storage_scope") == "session" for source in report["sources"]):
        raise ValueError("Historical guide contains session evidence")

    rows, matches, blockers, removed_references = prepare_guide(research_provider, payload)
    result = {
        "provider": provider,
        "status": "blocked" if blockers else "ready",
        "sources": matches,
        "blockers": blockers,
        "removed_unverified_references": removed_references,
    }
    if blockers:
        return result

    report.setdefault("workflow_trace", []).append(
        f"official_citation_migration:{removed_references}_unverified_references_removed"
    )
    set_publication_sources(payload, rows)
    if not apply:
        return result

    with WRITE_LOCK:
        if path.read_bytes() != original:
            raise ValueError("Guide changed during migration")
        backup = backup_guide(path, original)
        # Commit evidence first so an interrupted save leaves the old guide usable.
        persist_citation_rows(research_provider, rows)
        set_publication_sources(payload, rows)
        if path.read_bytes() != original:
            raise ValueError("Guide changed before atomic replacement")
        save_guide(payload)

    return {**result, "status": "migrated", "backup": backup.name}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("providers", nargs="+")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Back up and replace eligible guides")
    mode.add_argument("--dry-run", action="store_true", help="Check eligibility without saving (default)")
    args = parser.parse_args()
    providers = (
        [entry["slug"] for entry in list_prebuilt_providers()]
        if args.providers == ["all"]
        else args.providers
    )
    results = []
    for provider in providers:
        try:
            results.append(migrate_guide(provider, apply=args.apply))
        except (
            DatabaseError, GuideRepositoryError, OSError, ResearchServiceError,
            ScraperError, SQLAlchemyError, ValueError,
        ) as exc:
            results.append({
                "provider": provider,
                "status": "failed",
                "error": str(exc),
            })
    print(json.dumps(results, indent=2))
    return int(any(result["status"] in {"blocked", "failed"} for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
