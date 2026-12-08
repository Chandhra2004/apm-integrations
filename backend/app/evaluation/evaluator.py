import re

from app.agents.verification_agent import (
    validate_claim_evidence,
)


def contains_expected(text: str, expected: str) -> bool:

    pattern = (
        r"(?<![\w])"
        + re.escape(expected.casefold())
        + r"(?![\w])"
    )

    return bool(
        re.search(pattern, text.casefold())
    )


def evaluate_report(
    case: dict,
    report: dict,
) -> dict:

    claims = report.get("claims", [])

    supported = [
        claim
        for claim in claims
        if claim.get("status") == "SUPPORTED"
    ]

    supported_text = "\n".join(
        claim.get("statement", "")
        for claim in supported
    )

    evidence_map = {
        source["source_id"]: source
        for source in report.get("sources", [])
        if source.get("source_id")
    }

    citation_failures = []

    for claim in supported:

        valid, reason = validate_claim_evidence(
            claim,
            evidence_map,
        )

        if not valid:
            citation_failures.append(reason)

    group_results = []

    for alternatives in case.get(
        "expected_groups",
        [],
    ):

        matched = any(
            contains_expected(
                supported_text,
                expected,
            )
            for expected in alternatives
        )

        group_results.append({
            "expected": alternatives,
            "matched": matched,
        })

    forbidden_matches = [
        pattern
        for pattern in case.get(
            "forbidden_patterns",
            [],
        )
        if re.search(
            pattern,
            supported_text,
            re.IGNORECASE,
        )
    ]

    expected_statuses = case.get(
        "expected_statuses",
        [],
    )

    if expected_statuses:

        answer_pass = (
            report.get("status")
            in expected_statuses
            and not supported
        )

    else:

        answer_pass = (
            bool(supported)
            and all(
                item["matched"]
                for item in group_results
            )
            and not forbidden_matches
        )

    citation_pass = not citation_failures

    return {
        "id": case["id"],
        "provider": case["provider"],
        "question": case["question"],
        "report_status": report.get("status"),
        "passed": answer_pass and citation_pass,
        "answer_pass": answer_pass,
        "citation_pass": citation_pass,
        "expected_results": group_results,
        "forbidden_matches": forbidden_matches,
        "citation_failures": citation_failures,
        "supported_claim_count": len(supported),
        "supported_answer": supported_text,
        "reference_url": case.get("reference_url"),
        "manual_review_required": True,
    }


def summarize_results(results: list[dict]) -> dict:

    total = len(results)

    passed = sum(
        result.get("passed", False)
        for result in results
    )

    errors = sum(
        result.get("execution_error", False)
        for result in results
    )

    return {
        "total_cases": total,
        "passed": passed,
        "failed": total - passed,
        "execution_errors": errors,
        "automated_pass_rate": (
            round(passed / total * 100, 2)
            if total
            else None
        ),
        "evaluation_method": (
            "Deterministic reference matching "
            "and citation validation"
        ),
        "limitations": [
            "Keyword matching cannot establish semantic accuracy.",
            "Valid quotations may not support the full claim.",
            "Manual review is required.",
        ],
    }