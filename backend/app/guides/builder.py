import argparse
import json
import logging
from app.services.research_service import (
    run_publication_research,
    validate_publication_report,
)
from app.quality.approval import (
    build_integration_assessment,
)


from app.config import NVIDIA_MODEL

from app.guides.registry import (
    GUIDE_SCHEMA_VERSION,
    get_provider_config,
    get_provider_source_urls,
    get_research_provider_name,
    list_prebuilt_providers,
    is_registered_official_url,
)

from app.guides.repository import (
    save_guide,
    get_guide,
    try_load_guide,
    get_cache_freshness,
    GuideRepositoryError,
)

from app.guides.recovery import (
    REQUIRED_CATEGORIES,
    get_valid_supported_claims,
    recover_missing_categories,
)

from app.agents.evidence import (
    make_source_map,
    source_url,
)

from app.rag.ingestion import ingest_provider

from app.services.research_service import (
    run_research,
    DEFAULT_QUESTION,
)


from app.quality.schemas import (
    PrebuiltGuide,
    IntegrationAssessment,
)


logger = logging.getLogger(__name__)

MIN_SUPPORTED_CLAIMS = 3


def check_publication_eligibility(
    report: dict,
) -> dict:

    reasons = []

    if report.get("status") not in {
        "completed",
        "partial",
    }:

        reasons.append(
            "Research did not complete."
        )

    sources = report.get("sources", [])

    if not sources:

        reasons.append(
            "No documentation evidence."
        )

    try:

        source_map = make_source_map(sources)

        supported = get_valid_supported_claims(
            report
        )

    except ValueError as exc:

        return {
            "eligible": False,
            "supported_claims": 0,
            "missing_categories": sorted(
                REQUIRED_CATEGORIES
            ),
            "reasons": [
                "Invalid evidence structure: "
                + str(exc)
            ],
        }

    declared_supported = [
        claim
        for claim in report.get("claims", [])
        if claim.get("status") == "SUPPORTED"
    ]

    if len(supported) != len(
        declared_supported
    ):

        reasons.append(
            "One or more supported claims have "
            "invalid evidence references."
        )

    provider = report.get("provider", "")

    official_supported = []

    for claim in supported:

        official = all(
            is_registered_official_url(
                provider,
                source_url(
                    source_map[
                        reference["source_id"]
                    ]
                ),
            )
            for reference in claim["evidence"]
        )

        if official:

            official_supported.append(claim)

        else:

            reasons.append(
                "Supported claim cites a source "
                "outside the official provider registry."
            )

    categories = {
        claim["category"]
        for claim in official_supported
    }

    missing = sorted(
        REQUIRED_CATEGORIES - categories
    )

    if len(official_supported) < (
        MIN_SUPPORTED_CLAIMS
    ):

        reasons.append(
            "Insufficient supported claims."
        )

    if missing:

        reasons.append(
            "Missing required categories: "
            + ", ".join(missing)
        )

    return {
        "eligible": not reasons,
        "supported_claims": len(
            official_supported
        ),
        "missing_categories": missing,
        "reasons": list(dict.fromkeys(reasons)),
    }


def build_guide(
    provider_name: str,
    force_refresh: bool = False,
    recovery_attempts: int = 2,
) -> dict:

    config = get_provider_config(
        provider_name
    )

    if not config:

        raise ValueError(
            "Provider is not registered."
        )

    slug = config["slug"]

    prebuilt_enabled = config.get(
        "prebuilt",
        config.get(
            "prebuilt_enabled",
            False,
        ),
    )

    if not prebuilt_enabled:

        raise ValueError(
            "Prebuilt generation is disabled."
        )

    if not 0 <= recovery_attempts <= 2:

        raise ValueError(
            "Recovery attempts must be between 0 and 2."
        )

    existing = None

    try:

        existing = try_load_guide(slug)

    except GuideRepositoryError:

        logger.warning(
            "Existing guide for %s is unavailable.",
            slug,
        )

    if existing and not force_refresh:

        freshness = get_cache_freshness(
            existing
        )

        eligibility = check_publication_eligibility(
            existing.report
        )

        if (
            freshness["is_fresh"]
            and eligibility["eligible"]
        ):

            return {
                "provider": slug,
                "status": "cached",
                "result": get_guide(slug),
            }

    stage = "initialization"

    try:

        research_provider = (
            get_research_provider_name(slug)
        )

        stage = "documentation_ingestion"

        logger.info(
            "Ingesting documentation for %s",
            slug,
        )

        ingestion = ingest_provider(
            research_provider,
            discovered_urls=(
                get_provider_source_urls(slug)
            ),
        )

        if ingestion.get("status") not in {
            "success",
            "partial",
        }:

            return {
                "provider": slug,
                "status": "failed",
                "stage": stage,
                "reason": (
                    "Documentation ingestion failed."
                ),
                "previous_guide_preserved": (
                    existing is not None
                ),
                "ingestion": ingestion,
            }

        stage = "initial_research"

        logger.info(
            "Generating research for %s",
            slug,
        )

        report = run_publication_research(
            provider=provider_name,
            force_refresh=force_refresh,
            max_recovery_attempts=2,
        )   

        validate_publication_report(
            report,
            require_eligible=True,
        )

        initial_eligibility = (
            check_publication_eligibility(report)
        )

        recovery = {
            "initial_missing_categories": (
                initial_eligibility[
                    "missing_categories"
                ]
            ),
            "remaining_missing_categories": (
                initial_eligibility[
                    "missing_categories"
                ]
            ),
            "total_attempts": 0,
            "history": [],
        }

        if (
            not initial_eligibility["eligible"]
            and initial_eligibility[
                "missing_categories"
            ]
            and recovery_attempts > 0
        ):

            stage = "targeted_recovery"

            logger.info(
                "Recovering missing categories for %s: %s",
                slug,
                initial_eligibility[
                    "missing_categories"
                ],
            )

            report, recovery = (
                recover_missing_categories(
                    report=report,
                    provider=research_provider,
                    max_attempts_per_category=(
                        recovery_attempts
                    ),
                    max_total_attempts=(
                        recovery_attempts * 3
                    ),
                )
            )

        stage = "publication_validation"

        final_eligibility = (
            check_publication_eligibility(report)
        )

        if not final_eligibility["eligible"]:

            return {
                "provider": slug,
                "status": "rejected",
                "stage": stage,
                "initial_eligibility": (
                    initial_eligibility
                ),
                "eligibility": final_eligibility,
                "recovery": recovery,
                "previous_guide_preserved": (
                    existing is not None
                ),
                "report": report,
            }

        stage = "quality_assessment"

        assessment = IntegrationAssessment.model_validate(
            build_integration_assessment(report)
        )

        unique_urls = {
            source_url(source)
            for source in report.get("sources", [])
            if source_url(source)
        }

        stage = "schema_validation"

        guide = PrebuiltGuide.model_validate({
            "metadata": {
                "provider": slug,
                "display_name": config["name"],
                "category": config["category"],
                "origin": "prebuilt",
                "schema_version": (
                    GUIDE_SCHEMA_VERSION
                ),
                "review_status": "machine_checked",
                "generated_at": report[
                    "generated_at"
                ],
                "source_count": len(unique_urls),
                "model": NVIDIA_MODEL,
                "testing_status": report.get(
                    "testing_status",
                    "Documentation research only. "
                    "No real OAuth installation or "
                    "provider approval tested.",
                ),
            },
            "report": report,
            "assessment": assessment.model_dump(
                mode="json"
            ),
        })

        stage = "persistent_storage"

        saved = save_guide(
            guide,
            overwrite=True,
        )

        return {
            "provider": slug,
            "status": "generated",
            "initial_eligibility": (
                initial_eligibility
            ),
            "eligibility": final_eligibility,
            "recovery": recovery,
            "storage": saved,
        }

    except Exception as exc:

        logger.error(
            "Guide generation failed for %s "
            "during %s: %s",
            slug,
            stage,
            type(exc).__name__,
        )

        return {
            "provider": slug,
            "status": "failed",
            "stage": stage,
            "error_type": type(exc).__name__,
            "previous_guide_preserved": (
                existing is not None
            ),
        }


def build_all_guides(
    force_refresh: bool = False,
    recovery_attempts: int = 2,
    providers: list[str] | None = None,
) -> dict:

    selected = (
        providers
        if providers is not None
        else [
            config["slug"]
            for config in list_prebuilt_providers()
        ]
    )

    results = []

    for provider in selected:

        try:

            result = build_guide(
                provider_name=provider,
                force_refresh=force_refresh,
                recovery_attempts=recovery_attempts,
            )

        except Exception as exc:

            result = {
                "provider": provider,
                "status": "failed",
                "error_type": type(exc).__name__,
            }

        results.append(result)

        logger.info(
            "%s: %s",
            provider,
            result["status"],
        )

    counts = {
        "generated": 0,
        "cached": 0,
        "rejected": 0,
        "failed": 0,
    }

    for result in results:

        status = result["status"]

        counts[status] = (
            counts.get(status, 0) + 1
        )

    return {
        "total": len(results),
        **counts,
        "successful": (
            counts["generated"]
            + counts["cached"]
        ),
        "unsuccessful": (
            counts["failed"]
            + counts["rejected"]
        ),
        "retry_providers": [
            result["provider"]
            for result in results
            if result["status"] in {
                "failed",
                "rejected",
            }
        ],
        "results": results,
    }


def main():

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s "
            "%(levelname)s "
            "%(message)s"
        ),
    )

    parser = argparse.ArgumentParser(
        description=(
            "Generate evidence-backed OAuth guides."
        )
    )

    parser.add_argument(
        "provider",
        nargs="?",
    )

    parser.add_argument(
        "--all",
        action="store_true",
    )

    parser.add_argument(
        "--providers",
        nargs="+",
    )

    parser.add_argument(
        "--force-refresh",
        action="store_true",
    )

    parser.add_argument(
        "--recovery-attempts",
        type=int,
        choices=[0, 1, 2],
        default=2,
    )

    args = parser.parse_args()

    modes = sum([
        bool(args.provider),
        bool(args.all),
        bool(args.providers),
    ])

    if modes != 1:

        parser.error(
            "Choose a provider, --all, or --providers."
        )

    if args.all or args.providers:

        result = build_all_guides(
            force_refresh=args.force_refresh,
            recovery_attempts=(
                args.recovery_attempts
            ),
            providers=args.providers,
        )

    else:

        result = build_guide(
            provider_name=args.provider,
            force_refresh=args.force_refresh,
            recovery_attempts=(
                args.recovery_attempts
            ),
        )

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False,
    ))


if __name__ == "__main__":

    main()