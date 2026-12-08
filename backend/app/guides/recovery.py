from copy import deepcopy

from datetime import datetime, timezone

from app.agents.category_retrieval import (
    CATEGORY_QUERIES,
    retrieve_category,
)

from app.agents.evidence import (
    make_source_map,
    source_content,
    source_url,
    validate_claim_evidence,
)

from app.agents.research_agent import (
    generate_research,
)

from app.agents.verification_agent import (
    verify_claims,
)

from app.services.research_service import (
    run_research,
)


REQUIRED_CATEGORIES = {
    "app_registration",
    "oauth_flow",
    "permissions",
}


MAX_ATTEMPTS_PER_CATEGORY = 2

MAX_RECOVERY_ATTEMPTS = 6


def utc_now() -> str:

    return datetime.now(
        timezone.utc
    ).isoformat()


def get_valid_supported_claims(
    report: dict,
) -> list[dict]:

    source_map = make_source_map(
        report.get("sources", [])
    )

    supported = []

    for claim in report.get("claims", []):

        if claim.get("status") != "SUPPORTED":
            continue

        valid, _ = validate_claim_evidence(
            claim,
            source_map,
        )

        if valid:
            supported.append(claim)

    return supported


def get_missing_categories(
    report: dict,
) -> list[str]:

    categories = {
        claim["category"]
        for claim in get_valid_supported_claims(
            report
        )
    }

    return sorted(
        REQUIRED_CATEGORIES - categories
    )


def next_source_id(
    existing_ids: set[str],
) -> str:

    number = 1

    while f"S{number}" in existing_ids:

        number += 1

    return f"S{number}"


def source_identity(source: dict) -> tuple:

    return (
        source_url(source),
        source_content(source),
    )


def refresh_report_statistics(
    report: dict,
) -> dict:

    claims = report.get("claims", [])

    counts = {
        "SUPPORTED": 0,
        "PARTIALLY_SUPPORTED": 0,
        "UNVERIFIED": 0,
        "CONTRADICTED": 0,
    }

    source_map = make_source_map(
        report.get("sources", [])
    )

    for claim in claims:

        if claim.get("status") == "SUPPORTED":

            valid, reason = validate_claim_evidence(
                claim,
                source_map,
            )

            if not valid:

                claim["status"] = "UNVERIFIED"

                claim["reason"] = reason

        status = claim.get("status")

        if status in counts:

            counts[status] += 1

    total = len(claims)

    supported = counts["SUPPORTED"]

    support_rate = (
        round(
            supported / total * 100,
            1,
        )
        if total
        else None
    )

    # Retain the previous summary for compatibility
    # with the existing frontend.

    summary = dict(
        report.get("verification_summary", {})
    )

    summary.update({
        "total_claims": total,
        "supported": supported,
        "partially_supported": (
            counts["PARTIALLY_SUPPORTED"]
        ),
        "unverified": counts["UNVERIFIED"],
        "contradicted": counts["CONTRADICTED"],
        "supported_claims": supported,
        "partially_supported_claims": (
            counts["PARTIALLY_SUPPORTED"]
        ),
        "unverified_claims": counts["UNVERIFIED"],
        "contradicted_claims": counts["CONTRADICTED"],
        "support_rate": support_rate,
    })

    report["verification_summary"] = summary

    if supported:

        # A recovered guide remains partial because
        # other unanswered questions may still exist.

        report["status"] = "partial"

    elif claims:

        report["status"] = "insufficient_evidence"

    return report


def merge_recovery_report(
    original: dict,
    recovered: dict,
    category: str,
) -> tuple[dict, int]:

    merged = deepcopy(original)

    if (
        str(original.get("provider", "")).casefold()
        != str(recovered.get("provider", "")).casefold()
    ):

        raise ValueError(
            "Cannot merge reports from different providers."
        )

    original_sources = merged.setdefault(
        "sources",
        [],
    )

    original_claims = merged.setdefault(
        "claims",
        [],
    )

    original_map = make_source_map(
        original_sources
    )

    recovered_map = make_source_map(
        recovered.get("sources", [])
    )

    existing_ids = set(original_map)

    identity_map = {
        source_identity(source): source_id
        for source_id, source in original_map.items()
    }

    existing_claims = {
        (
            claim.get("category"),
            " ".join(
                claim.get("statement", "").split()
            ),
        )
        for claim in original_claims
        if claim.get("status") == "SUPPORTED"
    }

    added = 0

    for claim in recovered.get("claims", []):

        if claim.get("category") != category:
            continue

        if claim.get("status") != "SUPPORTED":
            continue

        valid, _ = validate_claim_evidence(
            claim,
            recovered_map,
        )

        if not valid:
            continue

        claim_key = (
            category,
            " ".join(
                claim["statement"].split()
            ),
        )

        if claim_key in existing_claims:
            continue

        new_claim = deepcopy(claim)

        new_references = []

        for reference in claim["evidence"]:

            source = recovered_map[
                reference["source_id"]
            ]

            identity = source_identity(source)

            if identity in identity_map:

                new_id = identity_map[identity]

            else:

                new_id = next_source_id(
                    existing_ids
                )

                new_source = deepcopy(source)

                new_source["source_id"] = new_id

                original_sources.append(
                    new_source
                )

                existing_ids.add(new_id)

                identity_map[identity] = new_id

            new_references.append({
                "source_id": new_id,
                "quote": reference["quote"],
            })

        new_claim["evidence"] = new_references

        valid, _ = validate_claim_evidence(
            new_claim,
            make_source_map(original_sources),
        )

        if not valid:
            continue

        original_claims.append(new_claim)

        existing_claims.add(claim_key)

        added += 1

    merged.setdefault(
        "workflow_trace",
        [],
    ).append(
        f"recovery:{category}:"
        f"{added}_supported_claims_added"
    )

    if added:

        merged = refresh_report_statistics(
            merged
        )

    return merged, added


def run_category_research(
    provider: str,
    category: str,
    attempt: int,
) -> dict:

    question = (
        f"[CATEGORY:{category}] "
        f"Find explicit documentation evidence for "
        f"{CATEGORY_QUERIES[category]}. "
        f"Return only supported {category} claims."
    )

    if attempt == 1:

        # Reuse the existing LangGraph workflow
        # with a focused category question.

        return run_research(
            provider=provider,
            question=question,
            force_refresh=False,
        )

    # Second attempt: use explicitly category-ranked
    # evidence rather than broad retrieval.

    evidence = retrieve_category(
        provider=provider,
        category=category,
        top_k=6,
    )

    sources = []

    for index, item in enumerate(
        evidence,
        start=1,
    ):

        sources.append({
            **item,
            "source_id": f"S{index}",
        })

    draft = generate_research(
        provider=provider,
        question=question,
        evidence=sources,
    )

    claims = verify_claims(
        draft.get("claims", []),
        sources,
    )

    report = {
        "provider": provider,
        "question": question,
        "status": "partial",
        "claims": claims,
        "sources": sources,
        "unanswered_questions": draft.get(
            "unanswered_questions",
            [],
        ),
        "errors": [],
        "verification_summary": {},
        "workflow_trace": [
            "category_specific_retrieval",
            "targeted_research",
            "semantic_verification",
        ],
        "generated_at": utc_now(),
    }

    return refresh_report_statistics(report)


def recover_missing_categories(
    report: dict,
    provider: str,
    max_attempts_per_category: int = (
        MAX_ATTEMPTS_PER_CATEGORY
    ),
    max_total_attempts: int = (
        MAX_RECOVERY_ATTEMPTS
    ),
) -> tuple[dict, dict]:

    if not 0 <= max_attempts_per_category <= 2:

        raise ValueError(
            "Recovery attempts must be between 0 and 2."
        )

    if not 0 <= max_total_attempts <= 6:

        raise ValueError(
            "Total recovery budget must be between 0 and 6."
        )

    current = deepcopy(report)

    initial_missing = get_missing_categories(
        current
    )

    history = []

    total_attempts = 0

    for category in initial_missing:

        for attempt in range(
            1,
            max_attempts_per_category + 1,
        ):

            if total_attempts >= max_total_attempts:
                break

            if category not in get_missing_categories(
                current
            ):
                break

            total_attempts += 1

            try:

                recovered = run_category_research(
                    provider=provider,
                    category=category,
                    attempt=attempt,
                )

                current, added = (
                    merge_recovery_report(
                        current,
                        recovered,
                        category,
                    )
                )

                history.append({
                    "category": category,
                    "attempt": attempt,
                    "status": (
                        "recovered"
                        if added
                        else "no_supported_claims"
                    ),
                    "added_claims": added,
                })

                if added:
                    break

            except Exception as exc:

                history.append({
                    "category": category,
                    "attempt": attempt,
                    "status": "failed",
                    "error_type": type(exc).__name__,
                })

    remaining = get_missing_categories(
        current
    )

    return current, {
        "initial_missing_categories": (
            initial_missing
        ),
        "remaining_missing_categories": remaining,
        "total_attempts": total_attempts,
        "recovery_successful": not remaining,
        "history": history,
    }