
"""
APM Integrations
Phase 5B - Integration guide service.

Responsibilities:
    - Prebuilt guide cache reuse
    - Dynamic provider research
    - Session-aware research
    - Source confirmation handling
    - Publication isolation
    - Engineering effort assessment
    - Approval assessment
    - Evidence trust metadata
    - Stale cache handling
    - Final authorization checks
    - Safe response serialization

No additional paid dependencies.
"""

from __future__ import annotations

import json
import logging

from copy import deepcopy
from datetime import datetime, timezone

from app.agents.evidence import quote_matches
from app.guides.registry import (
    resolve_provider_slug,
    get_provider_config,
    get_research_provider_name,
)

from app.guides.repository import (
    try_load_guide,
    get_cache_freshness,
)
from app.guides.walkthrough import add_live_walkthrough

from app.quality.approval import (
    build_integration_assessment,
)
from app.quality.assessment import MAX_DIFFICULTY_SCORE, difficulty_rating

from app.rag.domain_registry import (
    normalize_provider_name,
)

from app.services.research_service import (
    DEFAULT_QUESTION,

    ResearchServiceError,
    ResearchValidationError,
    ResearchAuthorizationError,
    PublicationPolicyError,

    authenticate_research_session,

    validate_research_request,

    execute_research,

    validate_publication_report,

    revalidate_research_report,

    serialize_research_report,

    remove_private_fields,

    redact_session_token,
)


# ============================================================
# Configuration
# ============================================================

logger = logging.getLogger(__name__)

GUIDE_SERVICE_VERSION = "2.0"

DEFAULT_CACHE_MAX_AGE_DAYS = 30

MAX_CACHE_AGE_DAYS = 365

MAX_RESPONSE_BYTES = 12 * 1024 * 1024

REQUIRED_GUIDE_CATEGORIES = {
    "app_registration",
    "oauth_flow",
    "permissions",
}

SUCCESS_STATUSES = {
    "completed",
    "partial",
}

VALID_REPORT_STATUSES = {
    "completed",
    "partial",
    "failed",
    "insufficient_evidence",
    "source_confirmation_required",
}


# ============================================================
# Exceptions
# ============================================================

class GuideServiceError(Exception):
    """Base guide service exception."""


class GuideCachePolicyError(GuideServiceError):
    """Cached guide violates current policy."""


class GuideAssessmentError(GuideServiceError):
    """Integration assessment could not be generated."""


class GuideResponseError(GuideServiceError):
    """Invalid integration service response."""


# ============================================================
# General helpers
# ============================================================

def utc_now_iso():

    return datetime.now(
        timezone.utc
    ).isoformat()


def as_dict(value):

    if isinstance(value, dict):

        return deepcopy(value)

    if hasattr(value, "model_dump"):

        return value.model_dump(
            mode="json"
        )

    raise GuideResponseError(
        "Expected dictionary or Pydantic model"
    )


def normalize_question(question):

    if not isinstance(question, str):

        return ""

    return " ".join(
        question.strip().split()
    ).casefold()


def is_default_guide_question(question):

    return (
        normalize_question(question)
        == normalize_question(DEFAULT_QUESTION)
    )


def validate_cache_age(max_age_days):

    if (
        isinstance(max_age_days, bool)
        or not isinstance(max_age_days, int)
        or not 1 <= max_age_days <= MAX_CACHE_AGE_DAYS
    ):

        raise ResearchValidationError(
            "Invalid cache maximum age"
        )

    return max_age_days


def get_provider_identity(provider):

    normalized = normalize_provider_name(
        provider
    )

    slug = resolve_provider_slug(
        normalized
    )

    if slug is None:

        return {
            "provider": normalized,
            "slug": None,
            "display_name": provider.strip(),
            "registered": False,
            "category": None,
        }

    config = get_provider_config(slug)

    return {
        "provider": get_research_provider_name(
            slug
        ),

        "slug": slug,

        "display_name": config.get(
            "name",
            normalized,
        ),

        "registered": True,

        "category": config.get("category"),
    }


# ============================================================
# Cache eligibility
# ============================================================

def determine_cache_eligibility(
    identity,
    question,
    *,
    session_id=None,
    force_refresh=False,
    prefer_cache=True,
    publication_safe=False,
    requested_categories=None,
    research_mode=None,
):

    if force_refresh:

        return False, "force_refresh"

    if not prefer_cache:

        return False, "cache_disabled"

    if session_id is not None:

        return False, "session_research"

    if publication_safe:

        return False, "publication_research"

    if not identity["registered"]:

        return False, "unregistered_provider"

    if requested_categories is not None:

        return False, "custom_categories"

    if research_mode not in (
        None,
        "full_guide",
    ):

        return False, "focused_research"

    if not is_default_guide_question(question):

        return False, "custom_question"

    return True, "eligible"


# ============================================================
# Cache policy validation
# ============================================================

def validate_curated_difficulty(report, assessment):
    """Verify editorial factor scores against the guide's public evidence."""
    difficulty = assessment.get("difficulty", {})
    factors = difficulty.get("factors", [])
    sources = {source["source_id"]: source for source in report["sources"]}
    if (
        len(factors) != 6
        or len({factor["name"] for factor in factors}) != 6
        or any(
            factor.get("score") not in (1, 2, 3) or not factor.get("evidence")
            for factor in factors
        )
    ):
        raise GuideCachePolicyError("Curated rating needs six evidence-backed factors")

    score = sum(factor["score"] for factor in factors)
    if (
        difficulty.get("maximum_score") != MAX_DIFFICULTY_SCORE
        or difficulty.get("coverage") != 100
        or difficulty.get("score") != score
        or difficulty.get("level") != difficulty_rating(score)
        or report.get("difficulty") != difficulty["level"]
    ):
        raise GuideCachePolicyError("Curated rating disagrees with its rubric")

    for factor in factors:
        for citation in factor["evidence"]:
            source = sources.get(citation["source_id"])
            if (
                not source
                or citation["source_url"] != source["source_url"]
                or not quote_matches(citation["quote"], source)
            ):
                raise GuideCachePolicyError("Curated rating cites missing or inconsistent evidence")


def validate_cached_guide(
    guide,
    identity,
):

    """
    Legacy guides without Phase 5B trust metadata
    are intentionally not promoted to trusted guides.

    Rebuild them using publication-safe research.
    """

    payload = as_dict(guide)

    report = as_dict(
        payload.get("report", {})
    )

    metadata = as_dict(
        payload.get("metadata", {})
    )

    if report.get("status") not in SUCCESS_STATUSES:

        raise GuideCachePolicyError(
            "Cached guide is not a successful report"
        )

    if normalize_provider_name(
        report.get("provider", "")
    ) != identity["provider"]:

        raise GuideCachePolicyError(
            "Cached guide provider mismatch"
        )

    if not is_default_guide_question(
        report.get("question", "")
    ):

        raise GuideCachePolicyError(
            "Cached guide question mismatch"
        )

    if metadata.get("origin") != "prebuilt":

        raise GuideCachePolicyError(
            "Guide does not have prebuilt origin"
        )

    try:

        validate_publication_report(
            report,

            require_eligible=True,
        )

    except ResearchServiceError:

        raise GuideCachePolicyError(
            "Cached guide failed publication policy"
        ) from None

    supported_categories = {
        claim.get("category")

        for claim in report.get("claims", [])

        if claim.get("status") == "SUPPORTED"
    }

    if not REQUIRED_GUIDE_CATEGORIES.issubset(
        supported_categories
    ):

        raise GuideCachePolicyError(
            "Cached guide is missing required categories"
        )

    assessment = payload.get("assessment")
    if report.get("difficulty_method") == "curated_rubric":
        validate_curated_difficulty(report, as_dict(assessment))

    return {
        "metadata": metadata,

        "report": report,

        "assessment": assessment,
    }


# ============================================================
# Cache loading
# ============================================================

def load_eligible_cached_guide(
    identity,
    *,
    max_age_days=DEFAULT_CACHE_MAX_AGE_DAYS,
    allow_stale=True,
):

    if not identity.get("slug"):

        return None, {
            "status": "miss",
            "reason": "unregistered_provider",
        }

    try:

        guide = try_load_guide(
            identity["slug"]
        )

    except Exception:

        return None, {
            "status": "miss",
            "reason": "cache_unavailable",
        }

    if guide is None:

        return None, {
            "status": "miss",
            "reason": "guide_not_found",
        }

    try:

        validated = validate_cached_guide(
            guide,
            identity,
        )

        freshness = get_cache_freshness(
            guide,

            max_age_days=max_age_days,
        )

        freshness = as_dict(freshness)

        is_fresh = freshness.get(
            "is_fresh"
        )

        if not isinstance(is_fresh, bool):

            raise GuideCachePolicyError(
                "Cache freshness is unavailable"
            )

        if not is_fresh and not allow_stale:

            return None, {
                "status": "miss",
                "reason": "stale_cache_disabled",
                "freshness": freshness,
            }

        return {
            **validated,

            "freshness": freshness,
        }, {
            "status": "hit",

            "reason": (
                "fresh_guide"
                if is_fresh
                else "stale_guide"
            ),

            "is_fresh": is_fresh,
        }

    except Exception:

        return None, {
            "status": "miss",
            "reason": "cache_policy_rejected",
        }


# ============================================================
# Evidence trust summary
# ============================================================

def build_evidence_trust_summary(report):

    sources = report.get("sources", [])

    official_chunks = 0

    session_chunks = 0

    unknown_chunks = 0

    official_urls = set()

    session_urls = set()

    for source in sources:

        trust = source.get("trust_status")

        scope = source.get("storage_scope")

        url = source.get("source_url")

        if trust == "official" and scope == "shared":

            official_chunks += 1

            if url:
                official_urls.add(url)

        elif (
            trust == "user_confirmed"
            and scope == "session"
        ):

            session_chunks += 1

            if url:
                session_urls.add(url)

        else:

            unknown_chunks += 1

    if unknown_chunks:

        trust_level = "unverified"

    elif official_chunks and session_chunks:

        trust_level = "mixed"

    elif session_chunks:

        trust_level = "user_confirmed"

    elif official_chunks:

        trust_level = "official"

    else:

        trust_level = "none"

    return {
        "trust_level": trust_level,

        "total_chunks": len(sources),

        "official_chunks": official_chunks,

        "session_chunks": session_chunks,

        "unknown_chunks": unknown_chunks,

        "official_sources": len(official_urls),

        "session_sources": len(session_urls),

        "unique_sources": len(
            official_urls | session_urls
        ),

        "contains_session_evidence": (
            session_chunks > 0
        ),

        "official_only": (
            official_chunks > 0
            and session_chunks == 0
            and unknown_chunks == 0
        ),

        "publication_eligible": (
            report.get("publication_eligible") is True
            and official_chunks > 0
            and session_chunks == 0
            and unknown_chunks == 0
        ),
    }


# ============================================================
# Quality assessment
# ============================================================

def build_guide_assessment(report):

    """
    Use the complete Phase 5 assessment builder.

    IMPORTANT:
        assess_integration() alone does not guarantee
        the required approval assessment field.

        build_integration_assessment() returns the
        complete IntegrationAssessment model.
    """

    if report.get("status") not in SUCCESS_STATUSES:

        return None

    supported = [
        claim

        for claim in report.get("claims", [])

        if claim.get("status") == "SUPPORTED"
    ]

    if not supported:

        return None

    assessment_report = deepcopy(report)

    # Only supported claims may contribute to
    # difficulty, approval and effort estimates.

    assessment_report["claims"] = supported

    try:

        assessment = build_integration_assessment(
            assessment_report
        )

        assessment = as_dict(assessment)

        required = {
            "difficulty",
            "engineering_effort",
            "approval",
            "agent_access",
        }

        if not required.issubset(
            assessment.keys()
        ):

            raise GuideAssessmentError(
                "Assessment fields are incomplete"
            )

        trust = build_evidence_trust_summary(
            report
        )

        limitations = assessment.get(
            "limitations", []
        )

        if not isinstance(limitations, list):

            limitations = []

        if trust["contains_session_evidence"]:

            limitations.append(
                "This assessment may depend on "
                "user-confirmed documentation that "
                "has not been independently verified "
                "as official."
            )

        limitations.append(
            "Engineering effort estimates are heuristic "
            "unless explicitly identified as documented "
            "or measured."
        )

        limitations.append(
            "Provider approval and live OAuth installation "
            "have not been tested."
        )

        assessment["limitations"] = list(
            dict.fromkeys(limitations)
        )

        assessment["evidence_trust"] = trust

        return assessment

    except Exception:

        logger.warning(
            "Integration assessment could not be generated"
        )

        raise GuideAssessmentError(
            "Integration assessment could not be generated"
        ) from None


def try_build_assessment(report):

    if report.get("status") not in SUCCESS_STATUSES:

        return None, {
            "status": "not_applicable",
            "reason": "research_not_successful",
        }

    try:

        assessment = build_guide_assessment(
            report
        )

        if assessment is None:

            return None, {
                "status": "unavailable",
                "reason": "no_supported_claims",
            }

        return assessment, {
            "status": "success",
        }

    except GuideAssessmentError:

        # Keep the supported research report even if
        # the optional assessment layer fails.

        return None, {
            "status": "failed",
            "reason": "assessment_generation_failed",
        }


# ============================================================
# Source confirmation response
# ============================================================

def build_confirmation_response(
    report,
    *,
    session_authenticated=False,
):

    candidates = report.get(
        "unconfirmed_candidates", []
    )

    if not isinstance(candidates, list):

        candidates = []

    required = (
        report.get("status")
        == "source_confirmation_required"
    )

    publication_safe = (
        report.get("publication_safe") is True
    )

    if publication_safe:

        candidates = []

        required = False

    if required:

        if session_authenticated:

            next_action = "confirm_sources"

        else:

            next_action = "create_session"

    else:

        next_action = None

    return {
        "required": required,

        "available": bool(candidates),

        "candidate_count": len(candidates),

        "candidates": candidates,

        "session_authenticated": (
            session_authenticated
        ),

        "can_confirm_sources": (
            session_authenticated
            and not publication_safe
            and bool(candidates)
        ),

        "next_action": next_action,

        "confirmation_scope": "session",

        "confirmation_is_official_verification": False,

        "message": (
            "Confirm relevant documentation sources "
            "before continuing research."
            if required
            else None
        ),
    }


# ============================================================
# Live guide metadata
# ============================================================

def build_live_metadata(
    identity,
    report,
):

    return {
        "provider": identity["provider"],

        "slug": identity["slug"],

        "display_name": identity["display_name"],

        "category": identity["category"],

        "registered": identity["registered"],

        "origin": "live",

        "generated_at": report.get(
            "generated_at",
            utc_now_iso(),
        ),

        "publication_safe": (
            report.get("publication_safe") is True
        ),

        "publication_eligible": (
            report.get("publication_eligible") is True
        ),

        "contains_session_evidence": (
            report.get("contains_session_evidence")
            is True
        ),

        "testing_status": report.get(
            "testing_status"
        ),
    }


# ============================================================
# Freshness helpers
# ============================================================

def build_live_freshness(report):

    return {
        "is_fresh": True,

        "age_days": 0,

        "generated_at": report.get(
            "generated_at"
        ),

        "cache_hit": False,

        "basis": "report_generation_time",

        "documentation_freshness_guaranteed": False,
    }


def build_response_warnings(
    report,
    trust,
    assessment_status,
    *,
    freshness=None,
    cache_hit=False,
):

    warnings = []

    if (
        cache_hit
        and freshness
        and freshness.get("is_fresh") is False
    ):

        warnings.append({
            "code": "STALE_GUIDE",

            "message": (
                "This cached guide exceeds the configured "
                "freshness period. Provider requirements "
                "may have changed."
            ),
        })

    if trust["contains_session_evidence"]:

        warnings.append({
            "code": "USER_CONFIRMED_EVIDENCE",

            "message": (
                "Some documentation was confirmed by "
                "the current session and is not verified "
                "as official provider documentation."
            ),
        })

        warnings.append({
            "code": "EXTERNAL_MODEL_PROCESSING",

            "message": (
                "Retrieved documentation may be processed "
                "by the configured external inference "
                "provider."
            ),
        })

    if report.get("status") == "partial":

        warnings.append({
            "code": "PARTIAL_RESEARCH",

            "message": (
                "Some claims or integration requirements "
                "remain unresolved."
            ),
        })

    if assessment_status.get("status") == "failed":

        warnings.append({
            "code": "ASSESSMENT_UNAVAILABLE",

            "message": (
                "The research report is available, "
                "but the structured assessment could "
                "not be generated."
            ),
        })

    return warnings


# ============================================================
# Response serialization
# ============================================================

def serialize_integration_response(
    response,
    *,
    session_id=None,
):

    result = remove_private_fields(
        deepcopy(response)
    )

    result = redact_session_token(
        result,
        session_id,
    )

    try:

        encoded = json.dumps(
            result,

            ensure_ascii=False,

            allow_nan=False,
        ).encode("utf-8")

    except (ValueError, TypeError):

        raise GuideResponseError(
            "Integration response is not serializable"
        ) from None

    if len(encoded) > MAX_RESPONSE_BYTES:

        raise GuideResponseError(
            "Integration response exceeds size limit"
        )

    return result


# ============================================================
# Final response policy
# ============================================================

def validate_response_policy(
    response,
    *,
    session_id=None,
    internal_state=None,
):

    report = response.get("report")

    if not isinstance(report, dict):

        raise GuideResponseError(
            "Integration response has no report"
        )

    status = report.get("status")

    if status not in VALID_REPORT_STATUSES:

        raise GuideResponseError(
            "Invalid integration report status"
        )

    if session_id is not None:

        authenticate_research_session(
            session_id,
            touch=False,
        )

    trust = build_evidence_trust_summary(
        report
    )

    if trust["unknown_chunks"]:

        raise ResearchAuthorizationError(
            "Response contains untrusted evidence"
        )

    if response.get("cache_hit"):

        if session_id is not None:

            raise GuideCachePolicyError(
                "Session research cannot use prebuilt cache"
            )

        if response.get("origin") != "prebuilt":

            raise GuideCachePolicyError(
                "Invalid cached response origin"
            )

        validate_publication_report(
            report,

            require_eligible=True,
        )

    if status in SUCCESS_STATUSES:

        revalidate_research_report(
            report,

            session_id=session_id,

            internal_state=internal_state,
        )

    else:

        if (
            report.get("claims")
            or report.get("sources")
        ):

            raise ResearchAuthorizationError(
                "Unsuccessful response contains evidence"
            )

        if response.get("assessment") is not None:

            raise GuideResponseError(
                "Unsuccessful research cannot have assessment"
            )

    if trust["contains_session_evidence"]:

        if session_id is None:

            raise ResearchAuthorizationError(
                "Private evidence requires authentication"
            )

        if response.get("origin") == "prebuilt":

            raise PublicationPolicyError(
                "Private evidence cannot enter prebuilt guides"
            )

        if response.get("publication_eligible"):

            raise PublicationPolicyError(
                "Private report cannot be published"
            )

    return True


# ============================================================
# Cached integration response
# ============================================================

def build_cached_response(
    identity,
    cached,
    cache_diagnostics,
):

    report = deepcopy(
        cached["report"]
    )

    # Recalculate derived fields from validated claims. Curated guides can
    # supply separately validated scores for their stated integration scope.

    assessment, assessment_status = (
        try_build_assessment(report)
    )
    if assessment is not None and report.get("difficulty_method") == "curated_rubric":
        assessment["difficulty"] = deepcopy(cached["assessment"]["difficulty"])

    trust = build_evidence_trust_summary(
        report
    )

    freshness = deepcopy(
        cached["freshness"]
    )

    freshness["cache_hit"] = True

    response = {
        "provider": identity["provider"],

        "origin": "prebuilt",

        "cache_hit": True,

        "freshness": freshness,

        "metadata": deepcopy(
            cached["metadata"]
        ),

        "report": report,

        "assessment": assessment,

        "assessment_status": assessment_status,

        "evidence_trust": trust,

        "source_confirmation": (
            build_confirmation_response(
                report,
                session_authenticated=False,
            )
        ),

        "publication_eligible": (
            trust["publication_eligible"]
        ),

        "contains_session_evidence": False,

        "session_authenticated": False,

        "cache_diagnostics": cache_diagnostics,

        "warnings": build_response_warnings(
            report,
            trust,
            assessment_status,

            freshness=freshness,

            cache_hit=True,
        ),

        "service_version": GUIDE_SERVICE_VERSION,

        "served_at": utc_now_iso(),
    }

    validate_response_policy(response)

    return serialize_integration_response(
        response
    )


# ============================================================
# Live integration response
# ============================================================

def build_live_response(
    identity,
    execution,
    *,
    session_id=None,
    cache_diagnostics=None,
):

    report = deepcopy(execution["report"])

    internal_state = execution[
        "internal_state"
    ]

    if report.get("status") in SUCCESS_STATUSES:

        revalidate_research_report(
            report,

            session_id=session_id,

            internal_state=internal_state,
        )

    assessment, assessment_status = (
        try_build_assessment(report)
    )
    if report.get("research_mode") == "full_guide" and report.get("status") in SUCCESS_STATUSES:
        add_live_walkthrough(report, assessment)

    trust = build_evidence_trust_summary(
        report
    )

    session_authenticated = (
        session_id is not None
    )

    response = {
        "provider": identity["provider"],

        "origin": "live",

        "cache_hit": False,

        "freshness": build_live_freshness(
            report
        ),

        "metadata": build_live_metadata(
            identity,
            report,
        ),

        "report": report,

        "assessment": assessment,

        "assessment_status": assessment_status,

        "evidence_trust": trust,

        "source_confirmation": (
            build_confirmation_response(
                report,

                session_authenticated=(
                    session_authenticated
                ),
            )
        ),

        "publication_eligible": (
            trust["publication_eligible"]
        ),

        "contains_session_evidence": (
            trust["contains_session_evidence"]
        ),

        "session_authenticated": (
            session_authenticated
        ),

        "cache_diagnostics": (
            cache_diagnostics
            or {
                "status": "bypassed",
                "reason": "live_research",
            }
        ),

        "warnings": build_response_warnings(
            report,
            trust,
            assessment_status,
        ),

        "service_version": GUIDE_SERVICE_VERSION,

        "served_at": utc_now_iso(),
    }

    # Validate again after assessment generation.
    # Approvals may have changed while processing.

    validate_response_policy(
        response,

        session_id=session_id,

        internal_state=internal_state,
    )

    response["report"] = (
        serialize_research_report(
            report,

            session_id=session_id,
        )
    )

    return serialize_integration_response(
        response,

        session_id=session_id,
    )


# ============================================================
# Main integration research service
# ============================================================

def research_integration(
    provider,
    question=DEFAULT_QUESTION,
    force_refresh=False,
    prefer_cache=True,
    *,
    session_id=None,
    publication_safe=False,
    research_mode=None,
    requested_categories=None,
    max_recovery_attempts=2,
    cache_max_age_days=DEFAULT_CACHE_MAX_AGE_DAYS,
    allow_stale=True,
):

    """
    Backward-compatible guide service.

    Existing usage:

        research_integration("slack")

        research_integration(
            "github",
            force_refresh=True
        )

    Session-aware usage:

        research_integration(
            "custom-provider",
            session_id=issued_token
        )

    Live research never writes to the prebuilt
    guide repository.
    """

    if not isinstance(prefer_cache, bool):

        raise ResearchValidationError(
            "prefer_cache must be boolean"
        )

    if not isinstance(allow_stale, bool):

        raise ResearchValidationError(
            "allow_stale must be boolean"
        )

    validate_cache_age(
        cache_max_age_days
    )

    validated = validate_research_request(
        provider,
        question,

        force_refresh=force_refresh,

        publication_safe=publication_safe,

        max_recovery_attempts=max_recovery_attempts,
    )

    if publication_safe and session_id is not None:

        raise PublicationPolicyError(
            "Publication research cannot use a session"
        )

    # Authenticate before making any cache or
    # research decisions.

    if session_id is not None:

        authenticate_research_session(
            session_id
        )

    identity = get_provider_identity(
        validated["provider"]
    )

    eligible, reason = (
        determine_cache_eligibility(
            identity,

            validated["question"],

            session_id=session_id,

            force_refresh=force_refresh,

            prefer_cache=prefer_cache,

            publication_safe=publication_safe,

            requested_categories=requested_categories,

            research_mode=research_mode,
        )
    )

    cache_diagnostics = {
        "status": "bypassed",
        "reason": reason,
    }

    if eligible:

        cached, cache_diagnostics = (
            load_eligible_cached_guide(
                identity,

                max_age_days=cache_max_age_days,

                allow_stale=allow_stale,
            )
        )

        if cached is not None:

            try:

                return build_cached_response(
                    identity,
                    cached,
                    cache_diagnostics,
                )

            except (
                GuideServiceError,
                ResearchServiceError,
            ):

                cache_diagnostics = {
                    "status": "miss",

                    "reason": (
                        "final_cache_validation_failed"
                    ),
                }

    execution = execute_research(
        identity["provider"],

        validated["question"],

        force_refresh,

        session_id=session_id,

        publication_safe=publication_safe,

        research_purpose=(
            "prebuilt_guide"
            if publication_safe
            else "live_research"
        ),

        research_mode=research_mode,

        requested_categories=requested_categories,

        max_recovery_attempts=max_recovery_attempts,
    )

    return build_live_response(
        identity,
        execution,

        session_id=session_id,

        cache_diagnostics=cache_diagnostics,
    )


# ============================================================
# Publication-only guide research
# ============================================================

def research_for_publication(
    provider,
    *,
    force_refresh=False,
    max_recovery_attempts=2,
):

    """
    Used by the guide builder.

    Generates a publication-safe report but does not
    save it automatically.

    Repository publication remains an explicit action.
    """

    result = research_integration(
        provider,

        question=DEFAULT_QUESTION,

        force_refresh=force_refresh,

        prefer_cache=False,

        session_id=None,

        publication_safe=True,

        research_mode="full_guide",

        max_recovery_attempts=max_recovery_attempts,
    )

    validate_publication_report(
        result["report"],

        require_eligible=True,
    )

    if result.get("assessment") is None:

        raise GuideAssessmentError(
            "Publication requires a complete assessment"
        )

    return result


# ============================================================
# Guide cache inspection
# ============================================================

def inspect_guide_cache(
    provider,
    *,
    max_age_days=DEFAULT_CACHE_MAX_AGE_DAYS,
):

    validate_cache_age(max_age_days)

    identity = get_provider_identity(
        provider
    )

    cached, diagnostics = (
        load_eligible_cached_guide(
            identity,

            max_age_days=max_age_days,

            allow_stale=True,
        )
    )

    return {
        "provider": identity["provider"],

        "slug": identity["slug"],

        "registered": identity["registered"],

        "cache_available": cached is not None,

        "diagnostics": diagnostics,

        "freshness": (
            cached["freshness"]
            if cached is not None
            else None
        ),

        "publication_safe": (
            cached is not None
        ),

        "checked_at": utc_now_iso(),
    }


# ============================================================
# Service health
# ============================================================

def get_guide_service_health():

    return {
        "status": "configured",

        "service_version": GUIDE_SERVICE_VERSION,

        "prebuilt_cache": True,

        "dynamic_provider_research": True,

        "session_aware_research": True,

        "server_session_authentication": True,

        "source_confirmation": True,

        "publication_isolation": True,

        "legacy_cache_trust_validation": True,

        "engineering_effort_assessment": True,

        "approval_assessment": True,

        "final_authorization_checks": True,

        "stale_cache_handling": True,

        "live_research_auto_publication": False,

        "default_cache_max_age_days": (
            DEFAULT_CACHE_MAX_AGE_DAYS
        ),

        "additional_dependencies": False,

        "checked_at": utc_now_iso(),
    }


# ============================================================
# CLI diagnostics
# ============================================================

if __name__ == "__main__":

    import argparse

    parser = argparse.ArgumentParser(
        description="APM integration guide service"
    )

    parser.add_argument(
        "--health",
        action="store_true",
    )

    parser.add_argument(
        "--inspect-cache",
        default=None,
    )

    parser.add_argument(
        "--provider",
        default=None,
    )

    parser.add_argument(
        "--question",
        default=DEFAULT_QUESTION,
    )

    parser.add_argument(
        "--force-refresh",
        action="store_true",
    )

    parser.add_argument(
        "--no-cache",
        action="store_true",
    )

    parser.add_argument(
        "--no-stale",
        action="store_true",
    )

    parser.add_argument(
        "--publication-safe",
        action="store_true",
    )

    parser.add_argument(
        "--recovery-attempts",
        type=int,
        choices=range(0, 7),
        default=2,
    )

    args = parser.parse_args()

    if args.inspect_cache:

        result = inspect_guide_cache(
            args.inspect_cache
        )

    elif args.provider:

        result = research_integration(
            args.provider,

            question=args.question,

            force_refresh=args.force_refresh,

            prefer_cache=not args.no_cache,

            allow_stale=not args.no_stale,

            publication_safe=args.publication_safe,

            max_recovery_attempts=(
                args.recovery_attempts
            ),
        )

    else:

        result = get_guide_service_health()

    print(json.dumps(
        result,

        indent=2,

        ensure_ascii=False,
    ))
