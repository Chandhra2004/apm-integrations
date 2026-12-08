
"""
APM Integrations
Phase 5B - Session-aware LangGraph research state.

Responsibilities:
- Research state initialization
- Session authorization context
- Source confirmation tracking
- Evidence trust and storage scope
- Publication-safe research
- Ingestion and retrieval diagnostics
- Category coverage
- Workflow tracing
- Structured error handling

Security:
State metadata is not an authentication mechanism.
Active source approvals must be validated by the
source registry and vector store.
"""

from __future__ import annotations

import math

from datetime import datetime, timezone
from typing import Any, Literal, TypedDict
from uuid import uuid4

from app.rag.domain_registry import (
    normalize_provider_name,
    validate_session_id,
)


# ============================================================
# Configuration
# ============================================================

STATE_SCHEMA_VERSION = "2.0"

MAX_QUESTION_LENGTH = 2000
MAX_TRACE_EVENTS = 100
MAX_STRUCTURED_ERRORS = 50
MAX_MESSAGE_LENGTH = 500

DEFAULT_RESEARCH_QUESTION = (
    "Generate a complete OAuth integration guide "
    "for an AI agent builder, including setup "
    "requirements, permissions, approval, effort "
    "and limitations."
)

RESEARCH_CATEGORIES = (
    "app_registration",
    "oauth_flow",
    "redirect_uri",
    "permissions",
    "approval",
    "security",
    "agent_capabilities",
    "human_intervention",
    "limitations",
    "setup_effort",
    "approval_timeline",
)

REQUIRED_GUIDE_CATEGORIES = (
    "app_registration",
    "oauth_flow",
    "permissions",
)


# ============================================================
# Type definitions
# ============================================================

ResearchMode = Literal[
    "full_guide",
    "focused",
]

ResearchPurpose = Literal[
    "live_research",
    "prebuilt_guide",
    "evaluation",
    "recovery",
]

ResearchVisibility = Literal[
    "shared",
    "session",
]

SourceTrustStatus = Literal[
    "official",
    "user_confirmed",
    "unconfirmed",
    "rejected",
    "blocked",
    "expired",
    "legacy_unverified",
]

StorageScope = Literal[
    "shared",
    "session",
    "none",
]

WorkflowStatus = Literal[
    "initialized",
    "running",
    "awaiting_confirmation",
    "completed",
    "partial",
    "insufficient_evidence",
    "failed",
    "cancelled",
]

AuthorizationStatus = Literal[
    "not_required",
    "pending",
    "validated",
    "denied",
    "expired",
    "revoked",
]

ConfirmationStatus = Literal[
    "not_required",
    "required",
    "partially_confirmed",
    "confirmed",
    "rejected",
    "expired",
]

NodeStatus = Literal[
    "started",
    "completed",
    "partial",
    "skipped",
    "failed",
    "blocked",
]

ErrorSeverity = Literal[
    "info",
    "warning",
    "error",
    "critical",
]


# ============================================================
# Exceptions
# ============================================================

class ResearchStateError(Exception):
    """Base research state error."""


class InvalidResearchState(ResearchStateError):
    """Invalid research state."""


class ResearchAuthorizationError(ResearchStateError):
    """Unauthorized research operation."""


class PublicationPolicyError(ResearchStateError):
    """Publication policy violation."""


# ============================================================
# Authorization context
# ============================================================

class AuthorizationContext(TypedDict, total=False):

    session_present: bool
    session_validated: bool

    authorization_status: AuthorizationStatus

    allow_shared_sources: bool
    allow_session_sources: bool
    allow_source_confirmation: bool
    allow_publication: bool

    publication_safe: bool

    validated_at: str | None
    expires_at: str | None
    last_revalidated_at: str | None

    revalidation_required: bool
    denial_reason: str | None


# ============================================================
# Source metadata
# ============================================================

class SourceCandidate(TypedDict, total=False):

    provider: str
    title: str
    url: str
    source_url: str
    hostname: str

    snippet: str
    topic: str
    origin: str
    score: float

    trust_status: SourceTrustStatus
    storage_scope: StorageScope

    official: bool
    eligible_for_research: bool
    publication_eligible: bool

    trust_reason: str

    discovered_at: str
    confirmed_at: str | None
    expires_at: str | None
    approval_generation: str | None


# ============================================================
# Source confirmation
# ============================================================

class SourceConfirmationState(TypedDict, total=False):

    required: bool
    status: ConfirmationStatus

    pending_sources: list[SourceCandidate]
    confirmed_sources: list[SourceCandidate]
    rejected_sources: list[SourceCandidate]
    expired_sources: list[SourceCandidate]

    pending_count: int
    confirmed_count: int
    rejected_count: int
    expired_count: int

    reason: str | None

    can_continue_without_confirmation: bool

    requested_at: str | None
    resolved_at: str | None


# ============================================================
# Evidence metadata
# ============================================================

class EvidenceChunk(TypedDict, total=False):

    id: int | str
    chunk_id: str
    source_id: str

    provider: str
    title: str

    source_url: str
    original_source_url: str
    approved_source_url: str
    source_hostname: str

    content: str
    content_type: str
    chunk_index: int

    retrieved_at: str
    verified_at: str | None

    score: float
    similarity_score: float
    semantic_similarity: float
    ranking_score: float

    oauth_relevance: float
    category_relevance: float
    query_relevance: float
    boilerplate_penalty: float

    retrieval_category: str | None
    retrieval_categories: list[str]

    trust_status: SourceTrustStatus
    storage_scope: StorageScope

    official: bool
    publication_eligible: bool

    expires_at: str | None
    approval_confirmed_at: str | None
    approval_generation: str | None


class EvidenceSummary(TypedDict, total=False):

    total_chunks: int
    official_chunks: int
    session_chunks: int

    publication_eligible_chunks: int
    non_publication_chunks: int

    unique_sources: int
    official_source_count: int
    session_source_count: int

    invalid_chunks: int

    has_session_evidence: bool
    all_evidence_official: bool
    publication_safe: bool

    last_updated_at: str


# ============================================================
# Ingestion diagnostics
# ============================================================

class SourceIngestionResult(TypedDict, total=False):

    url: str
    source_url: str
    final_url: str
    title: str

    status: str

    trust_status: SourceTrustStatus
    storage_scope: StorageScope

    chunks: int
    stored_chunks: int
    reused_chunks: int

    cache_hit: bool
    retry_count: int
    duration_seconds: float

    error_type: str | None
    error: str | None


class IngestionDiagnostics(TypedDict, total=False):

    status: str

    attempted_sources: int
    successful_sources: int
    failed_sources: int
    skipped_sources: int
    blocked_sources: int
    cached_sources: int

    official_sources: int
    session_sources: int

    total_chunks: int
    new_chunks: int
    reused_chunks: int
    shared_chunks: int
    session_chunks: int

    retry_count: int
    force_refresh: bool

    results: list[SourceIngestionResult]

    started_at: str | None
    completed_at: str | None
    duration_seconds: float


# ============================================================
# Retrieval diagnostics
# ============================================================

class RetrievalDiagnostics(TypedDict, total=False):

    status: str

    requested_top_k: int
    candidate_count: int
    vector_candidates: int

    invalid_candidates: int
    boilerplate_filtered: int
    duplicates_or_excluded: int
    authorization_filtered: int

    ranked_candidates: int
    returned_chunks: int

    shared_results: int
    session_results: int
    unique_sources: int

    minimum_similarity: float

    publication_safe: bool
    session_enabled: bool

    duration_seconds: float

    category_diagnostics: dict[str, Any]


# ============================================================
# Category coverage
# ============================================================

class CategoryCoverage(TypedDict, total=False):

    requested_categories: list[str]
    required_categories: list[str]

    retrieval_counts: dict[str, int]
    supported_claim_counts: dict[str, int]

    retrieved_categories: list[str]
    verified_categories: list[str]

    missing_retrieval_categories: list[str]
    missing_verified_categories: list[str]
    missing_required_categories: list[str]

    retrieval_coverage_percent: float
    verified_coverage_percent: float
    required_coverage_percent: float

    last_updated_at: str


# ============================================================
# Verification summary
# ============================================================

class VerificationSummary(TypedDict, total=False):

    total_claims: int
    supported_claims: int
    partially_supported_claims: int
    unverified_claims: int
    contradicted_claims: int
    unknown_status_claims: int

    support_rate: float | None
    verified_at: str | None


# ============================================================
# Workflow tracing and errors
# ============================================================

class WorkflowTraceEvent(TypedDict, total=False):

    event_id: str
    node: str
    status: NodeStatus
    message: str
    timestamp: str

    duration_seconds: float | None
    metrics: dict[str, Any]


class ResearchError(TypedDict, total=False):

    error_id: str
    node: str
    code: str
    message: str

    severity: ErrorSeverity
    recoverable: bool
    retryable: bool

    timestamp: str


class ResearchTiming(TypedDict, total=False):

    started_at: str
    completed_at: str | None
    duration_seconds: float | None

    node_durations: dict[str, float]


# ============================================================
# Main LangGraph state
# ============================================================

class ResearchState(TypedDict, total=False):

    """
    Existing fields are preserved.

    Nodes return partial state updates.

    Lists use replacement semantics rather than
    automatic concatenation to avoid duplicates.
    """

    # Existing fields.

    provider: str
    question: str
    force_refresh: bool

    indexed_chunks: int

    discovered_sources: list[dict]
    unconfirmed_candidates: list[dict]

    evidence: list[dict]
    verified_claims: list[dict]

    draft: dict
    report: dict

    errors: list[str]
    trace: list[str]

    # Research identity.

    research_id: str
    schema_version: str
    requested_provider: str

    research_mode: ResearchMode
    research_purpose: ResearchPurpose
    visibility: ResearchVisibility

    workflow_status: WorkflowStatus
    current_node: str

    # Authorization.

    session_id: str | None
    authorization: AuthorizationContext

    session_enabled: bool
    allow_session_sources: bool
    publication_safe: bool

    # Source tracking.

    official_sources: list[SourceCandidate]
    confirmed_sources: list[SourceCandidate]
    rejected_sources: list[SourceCandidate]
    blocked_sources: list[SourceCandidate]
    expired_sources: list[SourceCandidate]
    eligible_sources: list[SourceCandidate]

    source_confirmation_required: bool
    has_unconfirmed_candidates: bool

    source_confirmation: SourceConfirmationState

    discovery_status: str
    discovery_diagnostics: dict

    # Ingestion.

    shared_indexed_chunks: int
    session_indexed_chunks: int

    ingestion_status: str
    ingestion_diagnostics: IngestionDiagnostics

    # Retrieval.

    retrieval_status: str
    retrieval_diagnostics: RetrievalDiagnostics

    evidence_summary: EvidenceSummary

    requested_categories: list[str]
    category_coverage: CategoryCoverage
    missing_categories: list[str]

    # Verification.

    verification_summary: VerificationSummary
    verification_status: str

    unanswered_questions: list[str]

    # Publication.

    contains_session_evidence: bool
    publication_eligible: bool
    publication_blockers: list[str]

    # Recovery.

    recovery_attempts: int
    max_recovery_attempts: int
    recovery_history: list[dict]

    # Execution diagnostics.

    structured_errors: list[ResearchError]
    workflow_trace: list[WorkflowTraceEvent]

    timing: ResearchTiming

    created_at: str
    updated_at: str
    completed_at: str | None


# ============================================================
# General utilities
# ============================================================

def utc_now_iso() -> str:

    return datetime.now(timezone.utc).isoformat()


def parse_timestamp(value: str | None):

    if not isinstance(value, str):
        return None

    try:
        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            return None

        return parsed.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


def is_expired(expires_at: str | None) -> bool:

    if expires_at is None:
        return False

    parsed = parse_timestamp(expires_at)

    if parsed is None:
        return True

    return parsed <= datetime.now(timezone.utc)


def normalize_question(question: str) -> str:

    if not isinstance(question, str):
        raise InvalidResearchState(
            "Question must be a string"
        )

    question = question.strip()

    if not question:
        raise InvalidResearchState(
            "Question cannot be empty"
        )

    if len(question) > MAX_QUESTION_LENGTH:
        raise InvalidResearchState(
            "Question exceeds maximum length"
        )

    return question


def detect_research_mode(question: str) -> ResearchMode:

    terms = (
        "complete oauth",
        "complete integration",
        "full guide",
        "comprehensive guide",
        "integration guide",
        "complete guide",
        "end-to-end",
        "everything about",
    )

    if any(term in question.lower() for term in terms):
        return "full_guide"

    return "focused"


def normalize_categories(categories=None) -> list[str]:

    if categories is None:
        return []

    if not isinstance(categories, list):
        raise InvalidResearchState(
            "Categories must be a list"
        )

    result = []

    for category in categories:

        if not isinstance(category, str):
            raise InvalidResearchState(
                "Invalid research category"
            )

        category = (
            category.strip()
            .lower()
            .replace("-", "_")
            .replace(" ", "_")
        )

        if category not in RESEARCH_CATEGORIES:
            raise InvalidResearchState(
                "Unsupported research category"
            )

        if category not in result:
            result.append(category)

    return result


def safe_duration(value):

    if isinstance(value, bool):
        return None

    if not isinstance(value, (int, float)):
        return None

    if not math.isfinite(value) or value < 0:
        return None

    return round(float(value), 4)


def safe_count(value) -> int:

    if isinstance(value, bool):
        return 0

    if not isinstance(value, int) or value < 0:
        return 0

    return value


def safe_message(state, message) -> str:

    message = str(message)

    session_id = state.get("session_id")

    if isinstance(session_id, str) and session_id:
        message = message.replace(
            session_id,
            "[REDACTED]",
        )

    # This is defense-in-depth, not a general
    # secret detection mechanism.
    # Callers must provide sanitized messages.

    return message[:MAX_MESSAGE_LENGTH]


# ============================================================
# Default authorization context
# ============================================================

def create_authorization_context(
    session_id=None,
    *,
    publication_safe=False,
) -> AuthorizationContext:

    if publication_safe:
        session_id = None

    if session_id is not None:
        validate_session_id(session_id)

    return {
        "session_present": session_id is not None,
        "session_validated": False,

        "authorization_status": (
            "pending"
            if session_id is not None
            else "not_required"
        ),

        "allow_shared_sources": True,
        "allow_session_sources": False,
        "allow_source_confirmation": False,
        "allow_publication": publication_safe,

        "publication_safe": publication_safe,

        "validated_at": None,
        "expires_at": None,
        "last_revalidated_at": None,

        "revalidation_required": (
            session_id is not None
        ),

        "denial_reason": None,
    }


# ============================================================
# Default confirmation state
# ============================================================

def create_confirmation_state() -> SourceConfirmationState:

    return {
        "required": False,
        "status": "not_required",

        "pending_sources": [],
        "confirmed_sources": [],
        "rejected_sources": [],
        "expired_sources": [],

        "pending_count": 0,
        "confirmed_count": 0,
        "rejected_count": 0,
        "expired_count": 0,

        "reason": None,

        "can_continue_without_confirmation": True,

        "requested_at": None,
        "resolved_at": None,
    }


# ============================================================
# Default diagnostics
# ============================================================

def create_ingestion_diagnostics(
    force_refresh=False,
) -> IngestionDiagnostics:

    return {
        "status": "pending",

        "attempted_sources": 0,
        "successful_sources": 0,
        "failed_sources": 0,
        "skipped_sources": 0,
        "blocked_sources": 0,
        "cached_sources": 0,

        "official_sources": 0,
        "session_sources": 0,

        "total_chunks": 0,
        "new_chunks": 0,
        "reused_chunks": 0,
        "shared_chunks": 0,
        "session_chunks": 0,

        "retry_count": 0,
        "force_refresh": force_refresh,

        "results": [],

        "started_at": None,
        "completed_at": None,
        "duration_seconds": 0.0,
    }


def create_retrieval_diagnostics(
    publication_safe=False,
) -> RetrievalDiagnostics:

    return {
        "status": "pending",

        "requested_top_k": 0,
        "candidate_count": 0,
        "vector_candidates": 0,

        "invalid_candidates": 0,
        "boilerplate_filtered": 0,
        "duplicates_or_excluded": 0,
        "authorization_filtered": 0,

        "ranked_candidates": 0,
        "returned_chunks": 0,

        "shared_results": 0,
        "session_results": 0,
        "unique_sources": 0,

        "minimum_similarity": -1.0,

        "publication_safe": publication_safe,
        "session_enabled": False,

        "duration_seconds": 0.0,

        "category_diagnostics": {},
    }


# ============================================================
# Evidence trust helpers
# ============================================================

def is_official_evidence(evidence: dict) -> bool:

    return (
        evidence.get("trust_status") == "official"
        and evidence.get("storage_scope") == "shared"
        and evidence.get("official") is True
    )


def is_session_evidence(evidence: dict) -> bool:

    return (
        evidence.get("trust_status") == "user_confirmed"
        and evidence.get("storage_scope") == "session"
        and evidence.get("official") is False
        and evidence.get("publication_eligible") is False
    )


def is_publication_safe_evidence(evidence: dict) -> bool:

    return (
        is_official_evidence(evidence)
        and evidence.get("publication_eligible") is True
    )


def summarize_evidence(evidence: list[dict]) -> EvidenceSummary:

    official_count = 0
    session_count = 0
    publication_count = 0
    invalid_count = 0

    official_urls = set()
    session_urls = set()

    for item in evidence:

        if not isinstance(item, dict):
            invalid_count += 1
            continue

        url = item.get("source_url")

        if not isinstance(url, str) or not url:
            invalid_count += 1
            continue

        if is_official_evidence(item):

            official_count += 1
            official_urls.add(url)

            if is_publication_safe_evidence(item):
                publication_count += 1

        elif is_session_evidence(item):

            expiry = item.get("expires_at")

            if not expiry or is_expired(expiry):
                invalid_count += 1
                continue

            session_count += 1
            session_urls.add(url)

        else:
            invalid_count += 1

    total = len(evidence)

    return {
        "total_chunks": total,
        "official_chunks": official_count,
        "session_chunks": session_count,

        "publication_eligible_chunks": publication_count,

        "non_publication_chunks": (
            total - publication_count
        ),

        "unique_sources": len(
            official_urls | session_urls
        ),

        "official_source_count": len(official_urls),
        "session_source_count": len(session_urls),

        "invalid_chunks": invalid_count,

        "has_session_evidence": session_count > 0,

        "all_evidence_official": (
            total > 0 and official_count == total
        ),

        "publication_safe": (
            total > 0
            and publication_count == total
            and invalid_count == 0
        ),

        "last_updated_at": utc_now_iso(),
    }


# ============================================================
# Verification summary
# ============================================================

def summarize_verification(
    verified_claims: list[dict],
) -> VerificationSummary:

    counts = {
        "SUPPORTED": 0,
        "PARTIALLY_SUPPORTED": 0,
        "UNVERIFIED": 0,
        "CONTRADICTED": 0,
    }

    unknown = 0

    for claim in verified_claims:

        if not isinstance(claim, dict):
            unknown += 1
            continue

        status = claim.get("status")

        if isinstance(status, str) and status in counts:
            counts[status] += 1
        else:
            unknown += 1

    total = len(verified_claims)

    return {
        "total_claims": total,

        "supported_claims": counts["SUPPORTED"],

        "partially_supported_claims": (
            counts["PARTIALLY_SUPPORTED"]
        ),

        "unverified_claims": counts["UNVERIFIED"],
        "contradicted_claims": counts["CONTRADICTED"],
        "unknown_status_claims": unknown,

        "support_rate": (
            round(counts["SUPPORTED"] / total * 100, 2)
            if total else None
        ),

        "verified_at": utc_now_iso() if total else None,
    }


# ============================================================
# Category coverage
# ============================================================

def calculate_category_coverage(
    evidence,
    verified_claims,
    requested_categories=None,
    required_categories=None,
) -> CategoryCoverage:

    requested = normalize_categories(
        requested_categories
    )

    required = normalize_categories(
        required_categories
    )

    retrieval_counts = dict.fromkeys(
        RESEARCH_CATEGORIES, 0
    )

    supported_counts = dict.fromkeys(
        RESEARCH_CATEGORIES, 0
    )

    seen = set()

    for index, item in enumerate(evidence):

        if not isinstance(item, dict):
            continue

        categories = item.get(
            "retrieval_categories", []
        )

        categories = (
            list(categories)
            if isinstance(categories, list)
            else []
        )

        if item.get("retrieval_category"):
            categories.append(
                item["retrieval_category"]
            )

        identity = str(
            item.get("chunk_id")
            or item.get("id")
            or item.get("source_id")
            or index
        )

        for category in categories:

            if not isinstance(category, str):
                continue

            if category not in retrieval_counts:
                continue

            key = (identity, category)

            if key in seen:
                continue

            seen.add(key)

            retrieval_counts[category] += 1

    for claim in verified_claims:

        if not isinstance(claim, dict):
            continue

        if claim.get("status") != "SUPPORTED":
            continue

        category = claim.get("category")

        if (
            isinstance(category, str)
            and category in supported_counts
        ):
            supported_counts[category] += 1

    retrieved = [
        category for category in requested
        if retrieval_counts[category] > 0
    ]

    verified = [
        category for category in requested
        if supported_counts[category] > 0
    ]

    missing_retrieval = [
        category for category in requested
        if retrieval_counts[category] == 0
    ]

    missing_verified = [
        category for category in requested
        if supported_counts[category] == 0
    ]

    missing_required = [
        category for category in required
        if supported_counts[category] == 0
    ]

    def percentage(count, total):

        return round(count / total * 100, 2) if total else 0.0

    return {
        "requested_categories": requested,
        "required_categories": required,

        "retrieval_counts": retrieval_counts,
        "supported_claim_counts": supported_counts,

        "retrieved_categories": retrieved,
        "verified_categories": verified,

        "missing_retrieval_categories": missing_retrieval,
        "missing_verified_categories": missing_verified,
        "missing_required_categories": missing_required,

        "retrieval_coverage_percent": percentage(
            len(retrieved), len(requested)
        ),

        "verified_coverage_percent": percentage(
            len(verified), len(requested)
        ),

        "required_coverage_percent": percentage(
            len(required) - len(missing_required),
            len(required),
        ),

        "last_updated_at": utc_now_iso(),
    }


# ============================================================
# Research state factory
# ============================================================

def create_research_state(
    provider: str,
    question: str = DEFAULT_RESEARCH_QUESTION,
    force_refresh: bool = False,
    *,
    session_id: str | None = None,
    publication_safe: bool = False,
    research_mode: ResearchMode | None = None,
    research_purpose: ResearchPurpose = "live_research",
    requested_categories: list[str] | None = None,
    max_recovery_attempts: int = 2,
) -> ResearchState:

    requested_provider = provider

    provider = normalize_provider_name(provider)

    question = normalize_question(question)

    if not isinstance(force_refresh, bool):
        raise InvalidResearchState(
            "force_refresh must be boolean"
        )

    if not isinstance(publication_safe, bool):
        raise InvalidResearchState(
            "publication_safe must be boolean"
        )

    if research_purpose not in (
        "live_research",
        "prebuilt_guide",
        "evaluation",
        "recovery",
    ):
        raise InvalidResearchState(
            "Invalid research purpose"
        )

    if (
        isinstance(max_recovery_attempts, bool)
        or not isinstance(max_recovery_attempts, int)
        or not 0 <= max_recovery_attempts <= 6
    ):
        raise InvalidResearchState(
            "Invalid recovery attempt limit"
        )

    if research_purpose == "prebuilt_guide":
        publication_safe = True

    if publication_safe:
        session_id = None

    if session_id is not None:
        validate_session_id(session_id)

    research_mode = (
        research_mode or detect_research_mode(question)
    )

    if research_mode not in ("full_guide", "focused"):
        raise InvalidResearchState(
            "Invalid research mode"
        )

    categories = normalize_categories(
        requested_categories
    )

    if (
        research_mode == "full_guide"
        and requested_categories is None
    ):
        categories = list(RESEARCH_CATEGORIES)

    required = (
        list(REQUIRED_GUIDE_CATEGORIES)
        if research_mode == "full_guide"
        else []
    )

    now = utc_now_iso()

    return {

        # Existing fields.

        "provider": provider,
        "question": question,
        "force_refresh": force_refresh,

        "indexed_chunks": 0,

        "discovered_sources": [],
        "unconfirmed_candidates": [],

        "evidence": [],
        "verified_claims": [],

        "draft": {},
        "report": {},

        "errors": [],
        "trace": [],

        # Identity.

        "research_id": uuid4().hex,
        "schema_version": STATE_SCHEMA_VERSION,
        "requested_provider": requested_provider,

        "research_mode": research_mode,
        "research_purpose": research_purpose,

        "visibility": (
            "session"
            if session_id is not None
            else "shared"
        ),

        "workflow_status": "initialized",
        "current_node": "initialize",

        # Authorization.

        "session_id": session_id,

        "authorization": create_authorization_context(
            session_id,
            publication_safe=publication_safe,
        ),

        "session_enabled": False,
        "allow_session_sources": False,
        "publication_safe": publication_safe,

        # Sources.

        "official_sources": [],
        "confirmed_sources": [],
        "rejected_sources": [],
        "blocked_sources": [],
        "expired_sources": [],
        "eligible_sources": [],

        "source_confirmation_required": False,
        "has_unconfirmed_candidates": False,

        "source_confirmation": create_confirmation_state(),

        "discovery_status": "pending",
        "discovery_diagnostics": {},

        # Ingestion.

        "shared_indexed_chunks": 0,
        "session_indexed_chunks": 0,

        "ingestion_status": "pending",

        "ingestion_diagnostics": (
            create_ingestion_diagnostics(force_refresh)
        ),

        # Retrieval.

        "retrieval_status": "pending",

        "retrieval_diagnostics": (
            create_retrieval_diagnostics(publication_safe)
        ),

        "evidence_summary": summarize_evidence([]),

        "requested_categories": categories,

        "category_coverage": calculate_category_coverage(
            [], [], categories, required
        ),

        "missing_categories": categories.copy(),

        # Verification.

        "verification_summary": summarize_verification([]),
        "verification_status": "pending",

        "unanswered_questions": [],

        # Publication.

        "contains_session_evidence": False,
        "publication_eligible": False,

        "publication_blockers": [
            "Research has not been verified"
        ],

        # Recovery.

        "recovery_attempts": 0,
        "max_recovery_attempts": max_recovery_attempts,
        "recovery_history": [],

        # Diagnostics.

        "structured_errors": [],
        "workflow_trace": [],

        "timing": {
            "started_at": now,
            "completed_at": None,
            "duration_seconds": None,
            "node_durations": {},
        },

        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }


# ============================================================
# Session authorization
# ============================================================

def mark_session_validated(
    state: ResearchState,
    *,
    expires_at: str | None = None,
) -> dict:

    """
    Records an authentication result from a trusted
    server-side session service.

    Does NOT authenticate a session independently.
    """

    if state.get("publication_safe"):
        raise ResearchAuthorizationError(
            "Publication research cannot use session evidence"
        )

    session_id = state.get("session_id")

    if not session_id:
        raise ResearchAuthorizationError(
            "Session context is missing"
        )

    validate_session_id(session_id)

    if expires_at is not None and is_expired(expires_at):
        raise ResearchAuthorizationError(
            "Session authorization has expired"
        )

    now = utc_now_iso()

    authorization = dict(
        state.get("authorization", {})
    )

    authorization.update({
        "session_present": True,
        "session_validated": True,
        "authorization_status": "validated",

        "allow_shared_sources": True,
        "allow_session_sources": True,
        "allow_source_confirmation": True,
        "allow_publication": False,

        "publication_safe": False,

        "validated_at": now,
        "expires_at": expires_at,
        "last_revalidated_at": now,

        "revalidation_required": False,
        "denial_reason": None,
    })

    return {
        "authorization": authorization,
        "session_enabled": True,
        "allow_session_sources": True,
        "visibility": "session",
        "updated_at": now,
    }


def can_use_session_sources(state: ResearchState) -> bool:

    authorization = state.get("authorization", {})

    return bool(
        not state.get("publication_safe", False)
        and state.get("session_id")
        and state.get("session_enabled", False)
        and state.get("allow_session_sources", False)
        and authorization.get("session_validated", False)
        and authorization.get("authorization_status") == "validated"
        and authorization.get("allow_session_sources", False)
        and not authorization.get("revalidation_required", True)
        and not is_expired(authorization.get("expires_at"))
        and state.get("workflow_status") not in (
            "failed", "cancelled"
        )
    )


def get_authorized_session_id(
    state: ResearchState,
) -> str | None:

    if can_use_session_sources(state):
        return state.get("session_id")

    return None


def invalidate_session_authorization(
    state: ResearchState,
    *,
    status: AuthorizationStatus = "denied",
    reason: str = "Session authorization is unavailable",
) -> dict:

    if status not in ("denied", "expired", "revoked"):
        raise InvalidResearchState(
            "Invalid authorization failure status"
        )

    authorization = dict(
        state.get("authorization", {})
    )

    authorization.update({
        "session_validated": False,
        "authorization_status": status,

        "allow_shared_sources": False,
        "allow_session_sources": False,
        "allow_source_confirmation": False,
        "allow_publication": False,

        "revalidation_required": True,
        "denial_reason": safe_message(state, reason),
    })

    # Fail closed: discard generated content because
    # private evidence may have influenced the report.

    return {
        "session_id": None,

        "authorization": authorization,

        "session_enabled": False,
        "allow_session_sources": False,

        "workflow_status": "failed",

        "official_sources": [],
        "confirmed_sources": [],
        "eligible_sources": [],
        "discovered_sources": [],
        "unconfirmed_candidates": [],
        "rejected_sources": [],
        "blocked_sources": [],
        "expired_sources": [],

        "source_confirmation_required": False,
        "has_unconfirmed_candidates": False,

        "source_confirmation": create_confirmation_state(),

        "evidence": [],
        "draft": {},
        "verified_claims": [],
        "report": {},
        "unanswered_questions": [],

        "indexed_chunks": 0,
        "shared_indexed_chunks": 0,
        "session_indexed_chunks": 0,

        "discovery_diagnostics": {},

        "ingestion_diagnostics": (
            create_ingestion_diagnostics()
        ),

        "retrieval_diagnostics": (
            create_retrieval_diagnostics()
        ),

        "recovery_history": [],

        "errors": [],
        "trace": [],
        "structured_errors": [],
        "workflow_trace": [],

        "evidence_summary": summarize_evidence([]),

        "verification_summary": summarize_verification([]),

        "category_coverage": calculate_category_coverage(
            [],
            [],
            state.get("requested_categories", []),
            state.get("category_coverage", {}).get(
                "required_categories", []
            ),
        ),

        "missing_categories": list(
            state.get("requested_categories", [])
        ),

        "contains_session_evidence": False,
        "publication_eligible": False,

        "publication_blockers": [
            "Research authorization was invalidated"
        ],

        "updated_at": utc_now_iso(),
    }


# ============================================================
# Source confirmation tracking
# ============================================================

def build_source_confirmation_state(
    *,
    official_sources=None,
    confirmed_sources=None,
    unconfirmed_candidates=None,
    rejected_sources=None,
    expired_sources=None,
    publication_safe=False,
    session_authorized=False,
) -> SourceConfirmationState:

    official = [
        source
        for source in (official_sources or [])
        if (
            source.get("trust_status") == "official"
            and source.get("official") is True
            and source.get("eligible_for_research") is True
        )
    ]

    confirmed = []
    expired = list(expired_sources or [])

    if session_authorized and not publication_safe:

        for source in confirmed_sources or []:

            if source.get("trust_status") != "user_confirmed":
                continue

            expiry = source.get("expires_at")

            if not expiry or is_expired(expiry):
                expired.append(source)
                continue

            if source.get("eligible_for_research") is True:
                confirmed.append(source)

    pending = [
        source
        for source in (unconfirmed_candidates or [])
        if source.get("trust_status") == "unconfirmed"
    ]

    rejected = list(rejected_sources or [])

    eligible_count = len(official) + len(confirmed)

    required = (
        not publication_safe
        and eligible_count == 0
        and len(pending) > 0
    )

    if publication_safe:

        status = "not_required"
        reason = "Publication accepts official sources only"

    elif required:

        status = "required"
        reason = "No eligible sources are available"

    elif confirmed and pending:

        status = "partially_confirmed"
        reason = "Additional candidates remain unconfirmed"

    elif confirmed:

        status = "confirmed"
        reason = "Session-confirmed sources are available"

    elif expired and not official:

        status = "expired"
        reason = "Previously confirmed sources have expired"

    elif rejected and not official:

        status = "rejected"
        reason = "Candidate sources were rejected"

    else:

        status = "not_required"
        reason = None

    return {
        "required": required,
        "status": status,

        "pending_sources": pending,
        "confirmed_sources": confirmed,
        "rejected_sources": rejected,
        "expired_sources": expired,

        "pending_count": len(pending),
        "confirmed_count": len(confirmed),
        "rejected_count": len(rejected),
        "expired_count": len(expired),

        "reason": reason,

        "can_continue_without_confirmation": (
            eligible_count > 0
        ),

        "requested_at": (
            utc_now_iso() if required else None
        ),

        "resolved_at": (
            utc_now_iso() if confirmed else None
        ),
    }


# ============================================================
# Evidence policy validation
# ============================================================

def validate_evidence_policy(
    state: ResearchState,
    evidence: list[dict],
) -> None:

    """
    Metadata validation only.

    The vector store must independently verify
    session ownership and approval generation.
    """

    provider = state.get("provider")

    for item in evidence:

        if not isinstance(item, dict):
            raise InvalidResearchState(
                "Invalid evidence object"
            )

        if item.get("provider") != provider:
            raise ResearchAuthorizationError(
                "Evidence provider mismatch"
            )

        if not item.get("source_url"):
            raise InvalidResearchState(
                "Evidence source URL is missing"
            )

        content = item.get("content")

        if not isinstance(content, str) or not content.strip():
            raise InvalidResearchState(
                "Evidence content is missing"
            )

        if state.get("publication_safe"):

            if not is_publication_safe_evidence(item):
                raise PublicationPolicyError(
                    "Non-publication evidence detected"
                )

        if is_official_evidence(item):
            continue

        if is_session_evidence(item):

            if not can_use_session_sources(state):
                raise ResearchAuthorizationError(
                    "Session evidence is not authorized"
                )

            expiry = item.get("expires_at")

            if not expiry or is_expired(expiry):
                raise ResearchAuthorizationError(
                    "Session evidence has expired"
                )

            continue

        raise ResearchAuthorizationError(
            "Unsupported evidence trust or storage scope"
        )


# ============================================================
# Publication policy
# ============================================================

def evaluate_publication_policy(
    state: ResearchState,
) -> dict:

    blockers = []

    evidence = state.get("evidence", [])
    claims = state.get("verified_claims", [])

    summary = summarize_evidence(evidence)
    verification = summarize_verification(claims)

    if not state.get("publication_safe"):
        blockers.append(
            "Research is not publication-safe"
        )

    if state.get("session_id") is not None:
        blockers.append(
            "Private session context is present"
        )

    if state.get("visibility") == "session":
        blockers.append(
            "Session research cannot be published"
        )

    if not evidence:
        blockers.append("No evidence is available")

    if summary["non_publication_chunks"]:
        blockers.append(
            "Non-publication evidence is present"
        )

    if summary["invalid_chunks"]:
        blockers.append(
            "Invalid evidence metadata is present"
        )

    if verification["supported_claims"] == 0:
        blockers.append(
            "No supported claims are available"
        )

    if verification["contradicted_claims"]:
        blockers.append(
            "Contradicted claims are present"
        )

    if state.get("research_mode") == "full_guide":

        coverage = calculate_category_coverage(
            evidence,
            claims,
            state.get("requested_categories", []),
            list(REQUIRED_GUIDE_CATEGORIES),
        )

        if coverage["missing_required_categories"]:
            blockers.append(
                "Required guide categories are missing"
            )

    if state.get("workflow_status") not in (
        "completed", "partial"
    ):
        blockers.append(
            "Research has not completed successfully"
        )

    contains_session_evidence = any(
        item.get("storage_scope") == "session"
        or item.get("trust_status") == "user_confirmed"
        for item in evidence
        if isinstance(item, dict)
    )

    if contains_session_evidence:
        blockers.append(
            "Session-confirmed evidence is present"
        )

    return {
        "publication_eligible": not blockers,
        "publication_blockers": blockers,
        "contains_session_evidence": contains_session_evidence,
    }


# ============================================================
# Refresh derived state
# ============================================================

def refresh_derived_state(
    state: ResearchState,
) -> dict:

    evidence = state.get("evidence", [])
    claims = state.get("verified_claims", [])

    validate_evidence_policy(state, evidence)

    required = (
        list(REQUIRED_GUIDE_CATEGORIES)
        if state.get("research_mode") == "full_guide"
        else []
    )

    coverage = calculate_category_coverage(
        evidence,
        claims,
        state.get("requested_categories", []),
        required,
    )

    return {
        "evidence_summary": summarize_evidence(evidence),

        "verification_summary": summarize_verification(
            claims
        ),

        "category_coverage": coverage,

        "missing_categories": (
            coverage["missing_verified_categories"]
        ),

        **evaluate_publication_policy(state),

        "updated_at": utc_now_iso(),
    }


# ============================================================
# Safe workflow tracing
# ============================================================

SAFE_TRACE_METRICS = {
    "source_count",
    "official_sources",
    "confirmed_sources",
    "unconfirmed_candidates",
    "indexed_chunks",
    "shared_chunks",
    "session_chunks",
    "retrieved_chunks",
    "supported_claims",
    "total_claims",
    "failed_sources",
    "cached_sources",
    "recovery_attempts",
    "support_rate",
    "duration_seconds",
}


def sanitize_trace_metrics(metrics=None) -> dict:

    if not isinstance(metrics, dict):
        return {}

    result = {}

    for key, value in metrics.items():

        if key not in SAFE_TRACE_METRICS:
            continue

        if value is None:
            result[key] = None

        elif isinstance(value, bool):
            result[key] = value

        elif (
            isinstance(value, (int, float))
            and math.isfinite(value)
        ):
            result[key] = value

    return result


def append_workflow_trace(
    state: ResearchState,
    node: str,
    status: NodeStatus,
    message: str,
    *,
    duration_seconds=None,
    metrics=None,
) -> dict:

    if status not in (
        "started",
        "completed",
        "partial",
        "skipped",
        "failed",
        "blocked",
    ):
        raise InvalidResearchState(
            "Invalid workflow node status"
        )

    node = safe_message(state, node)[:100]
    message = safe_message(state, message)

    duration = safe_duration(duration_seconds)

    event = {
        "event_id": uuid4().hex,
        "node": node,
        "status": status,
        "message": message,
        "timestamp": utc_now_iso(),
        "duration_seconds": duration,
        "metrics": sanitize_trace_metrics(metrics),
    }

    structured = list(
        state.get("workflow_trace", [])
    )

    structured.append(event)

    legacy = list(state.get("trace", []))

    legacy.append(f"{node}: {message}")

    timing = dict(state.get("timing", {}))

    durations = dict(
        timing.get("node_durations", {})
    )

    if duration is not None:

        durations[node] = round(
            durations.get(node, 0.0) + duration,
            4,
        )

    timing["node_durations"] = durations

    return {
        "current_node": node,

        "workflow_trace": structured[-MAX_TRACE_EVENTS:],

        "trace": legacy[-MAX_TRACE_EVENTS:],

        "timing": timing,

        "updated_at": utc_now_iso(),
    }


# ============================================================
# Structured error handling
# ============================================================

def append_research_error(
    state: ResearchState,
    *,
    node: str,
    code: str,
    message: str,
    severity: ErrorSeverity = "error",
    recoverable: bool = True,
    retryable: bool = False,
) -> dict:

    if severity not in (
        "info", "warning", "error", "critical"
    ):
        raise InvalidResearchState(
            "Invalid error severity"
        )

    if (
        not isinstance(recoverable, bool)
        or not isinstance(retryable, bool)
    ):
        raise InvalidResearchState(
            "Invalid error recovery flags"
        )

    node = safe_message(state, node)[:100]
    code = safe_message(state, code)[:100]
    message = safe_message(state, message)

    error = {
        "error_id": uuid4().hex,
        "node": node,
        "code": code,
        "message": message,
        "severity": severity,
        "recoverable": recoverable,
        "retryable": retryable,
        "timestamp": utc_now_iso(),
    }

    structured = list(
        state.get("structured_errors", [])
    )

    structured.append(error)

    legacy = list(state.get("errors", []))

    if severity != "info":
        legacy.append(f"{node}: {message}")

    updates = {
        "structured_errors": (
            structured[-MAX_STRUCTURED_ERRORS:]
        ),

        "errors": legacy[-MAX_STRUCTURED_ERRORS:],

        "updated_at": utc_now_iso(),
    }

    if not recoverable and severity in ("error", "critical"):

        updates.update({
            "workflow_status": "failed",
            "publication_eligible": False,
            "publication_blockers": [
                "Research encountered a terminal error"
            ],
        })

    return updates


# ============================================================
# State validation
# ============================================================

def validate_research_state(
    state: ResearchState,
) -> None:

    if not isinstance(state, dict):
        raise InvalidResearchState(
            "Research state must be a dictionary"
        )

    provider = state.get("provider")

    if not isinstance(provider, str):
        raise InvalidResearchState(
            "Research provider is missing"
        )

    normalize_provider_name(provider)

    normalize_question(
        state.get("question", "")
    )

    session_id = state.get("session_id")

    if session_id is not None:
        validate_session_id(session_id)

    if state.get("publication_safe"):

        if (
            session_id is not None
            or state.get("session_enabled")
            or state.get("allow_session_sources")
            or state.get("visibility") == "session"
        ):
            raise PublicationPolicyError(
                "Publication research contains private context"
            )

    if state.get("allow_session_sources"):

        if not can_use_session_sources(state):
            raise ResearchAuthorizationError(
                "Inconsistent session authorization"
            )

    evidence = state.get("evidence", [])

    if not isinstance(evidence, list):
        raise InvalidResearchState(
            "Evidence must be a list"
        )

    validate_evidence_policy(state, evidence)


# ============================================================
# Finalize research
# ============================================================

def finalize_research_state(
    state: ResearchState,
    status: WorkflowStatus,
) -> dict:

    """
    Final state update.

    Active database approvals must be revalidated
    by the workflow before successful finalization.
    """

    if status not in (
        "completed",
        "partial",
        "insufficient_evidence",
        "awaiting_confirmation",
        "failed",
        "cancelled",
    ):
        raise InvalidResearchState(
            "Invalid final workflow status"
        )

    if (
        state.get("workflow_status") in ("failed", "cancelled")
        and status in ("completed", "partial")
    ):
        raise InvalidResearchState(
            "Terminal failure cannot become successful research"
        )

    now = utc_now_iso()

    timing = dict(state.get("timing", {}))

    started = parse_timestamp(
        timing.get("started_at")
    )

    completed = parse_timestamp(now)

    duration = None

    if started is not None and completed is not None:

        duration = safe_duration(
            (completed - started).total_seconds()
        )

    timing.update({
        "completed_at": now,
        "duration_seconds": duration,
    })

    if status in ("completed", "partial"):

        validate_research_state(state)

        if not state.get("evidence"):
            raise InvalidResearchState(
                "Successful research requires evidence"
            )

        derived = refresh_derived_state({
            **state,
            "workflow_status": status,
        })

    else:

        derived = {
            "publication_eligible": False,

            "publication_blockers": [
                "Research did not complete successfully"
            ],
        }

    return {
        **derived,

        "workflow_status": status,
        "current_node": "finalize",

        "timing": timing,

        "completed_at": now,
        "updated_at": now,
    }


# ============================================================
# Safe state diagnostics
# ============================================================

def get_state_diagnostics(
    state: ResearchState,
) -> dict:

    """
    Returns allowlisted diagnostics without exposing
    session credentials or raw evidence content.
    """

    authorization = state.get("authorization", {})

    return {
        "research_id": state.get("research_id"),

        "schema_version": state.get(
            "schema_version",
            STATE_SCHEMA_VERSION,
        ),

        "provider": state.get("provider"),

        "research_mode": state.get("research_mode"),
        "research_purpose": state.get("research_purpose"),

        "workflow_status": state.get("workflow_status"),
        "current_node": state.get("current_node"),

        "visibility": state.get("visibility", "shared"),

        "publication_safe": state.get(
            "publication_safe", False
        ),

        "publication_eligible": state.get(
            "publication_eligible", False
        ),

        "session_present": bool(
            state.get("session_id")
        ),

        "session_enabled": can_use_session_sources(state),

        "authorization_status": authorization.get(
            "authorization_status", "not_required"
        ),

        "source_counts": {
            "official": len(
                state.get("official_sources", [])
            ),

            "confirmed": len(
                state.get("confirmed_sources", [])
            ),

            "unconfirmed": len(
                state.get("unconfirmed_candidates", [])
            ),

            "rejected": len(
                state.get("rejected_sources", [])
            ),

            "blocked": len(
                state.get("blocked_sources", [])
            ),

            "expired": len(
                state.get("expired_sources", [])
            ),
        },

        "source_confirmation_required": state.get(
            "source_confirmation_required", False
        ),

        "indexed_chunks": safe_count(
            state.get("indexed_chunks", 0)
        ),

        "shared_indexed_chunks": safe_count(
            state.get("shared_indexed_chunks", 0)
        ),

        "session_indexed_chunks": safe_count(
            state.get("session_indexed_chunks", 0)
        ),

        "evidence_summary": summarize_evidence(
            state.get("evidence", [])
        ),

        "verification_summary": summarize_verification(
            state.get("verified_claims", [])
        ),

        "recovery_attempts": safe_count(
            state.get("recovery_attempts", 0)
        ),

        "error_count": len(state.get("errors", [])),

        "trace_event_count": len(
            state.get("workflow_trace", [])
        ),

        "created_at": state.get("created_at"),
        "updated_at": state.get("updated_at"),
        "completed_at": state.get("completed_at"),
    }


# ============================================================
# Health diagnostics
# ============================================================

def get_research_state_health() -> dict:

    return {
        "status": "configured",
        "schema_version": STATE_SCHEMA_VERSION,

        "state_type": "TypedDict",
        "partial_updates_supported": True,
        "automatic_list_reducers": False,

        "session_aware": True,
        "session_access_default": "denied",

        "publication_safe_mode": True,
        "source_confirmation_tracking": True,
        "evidence_trust_tracking": True,

        "ingestion_diagnostics": True,
        "retrieval_diagnostics": True,

        "structured_workflow_trace": True,
        "structured_error_handling": True,

        "category_count": len(RESEARCH_CATEGORIES),

        "research_categories": list(
            RESEARCH_CATEGORIES
        ),

        "required_guide_categories": list(
            REQUIRED_GUIDE_CATEGORIES
        ),

        "maximum_trace_events": MAX_TRACE_EVENTS,

        "maximum_structured_errors": (
            MAX_STRUCTURED_ERRORS
        ),

        "network_required": False,
        "llm_required": False,
        "additional_dependencies": False,

        "checked_at": utc_now_iso(),
    }


# ============================================================
# CLI
# ============================================================

if __name__ == "__main__":

    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(
        description="Research state diagnostics"
    )

    parser.add_argument(
        "provider",
        nargs="?",
        default="slack",
    )

    parser.add_argument(
        "--question",
        default=DEFAULT_RESEARCH_QUESTION,
    )

    parser.add_argument(
        "--health",
        action="store_true",
    )

    parser.add_argument(
        "--publication-safe",
        action="store_true",
    )

    parser.add_argument(
        "--simulate-session",
        action="store_true",
    )

    parser.add_argument(
        "--mode",
        choices=["full_guide", "focused"],
    )

    args = parser.parse_args()

    try:

        if args.health:

            result = get_research_state_health()

        else:

            state = create_research_state(
                provider=args.provider,
                question=args.question,

                session_id=(
                    "a" * 43
                    if args.simulate_session
                    else None
                ),

                publication_safe=args.publication_safe,

                research_mode=args.mode,
            )

            validate_research_state(state)

            result = get_state_diagnostics(state)

        print(json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        ))

    except Exception as exc:

        print(json.dumps({
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": "State operation failed",
        }, indent=2))

        sys.exit(1)
