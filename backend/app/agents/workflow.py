
"""
APM Integrations
Phase 5B - Session-aware research workflow.

Workflow:
    Initialize
    Authorize
    Discover
    Ingest
    Retrieve
    Research
    Verify
    Recover missing categories
    Revalidate
    Report

Security:
    - Official evidence uses shared storage.
    - Confirmed evidence uses session storage.
    - Unconfirmed sources are never ingested.
    - Publication research excludes private evidence.
    - Active approvals are revalidated before model
      calls and before report generation.

No additional paid services are required.
"""

from __future__ import annotations

import inspect
import logging
import time

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from langgraph.graph import StateGraph, START, END

from app.agents.state import (
    ResearchState,
    RESEARCH_CATEGORIES,
    REQUIRED_GUIDE_CATEGORIES,
    create_research_state,
    validate_research_state,
    validate_evidence_policy,
    can_use_session_sources,
    get_authorized_session_id,
    invalidate_session_authorization,
    build_source_confirmation_state,
    summarize_evidence,
    summarize_verification,
    calculate_category_coverage,
    append_workflow_trace,
    append_research_error,
    refresh_derived_state,
    finalize_research_state,
    get_state_diagnostics,
    utc_now_iso,
)

from app.agents.research_agent import generate_research
from app.agents.verification_agent import verify_claims
from app.agents.evidence import validate_claim_evidence

from app.database import (
    init_db,
    count_shared_document_chunks,
    count_session_document_chunks,
    load_session_document_chunks,
)

from app.rag.domain_registry import (
    normalize_provider_name,
    normalize_source_url,
    classify_source,
    is_curated_official_source,
    get_source_decision,
)

from app.rag.discovery import discover_sources
from app.rag.sources import resolve_sources
from app.rag.ingestion import ingest_provider
from app.rag.retriever import retrieve_documents

from app.rag import retriever as retrieval_module


# ============================================================
# Configuration
# ============================================================

logger = logging.getLogger(__name__)

WORKFLOW_VERSION = "2.0"

MAX_FULL_GUIDE_EVIDENCE = 24
MAX_FOCUSED_EVIDENCE = 6
MAX_RECOVERY_EVIDENCE = 5
MAX_RECOVERY_ATTEMPTS = 6
MAX_REPORT_CLAIMS = 24
MAX_SOURCE_CANDIDATES = 20

DEFAULT_MIN_SIMILARITY = 0.15

CATEGORY_QUERIES = {
    "app_registration": (
        "OAuth application registration developer console "
        "client ID client secret application configuration"
    ),
    "oauth_flow": (
        "OAuth authorization code flow authorization endpoint "
        "access token exchange authentication"
    ),
    "redirect_uri": (
        "OAuth redirect URI callback URL registration "
        "HTTPS localhost PKCE redirect restrictions"
    ),
    "permissions": (
        "OAuth scopes permissions access levels "
        "least privilege read write user consent"
    ),
    "approval": (
        "OAuth application approval review verification "
        "administrator consent marketplace publication"
    ),
    "security": (
        "OAuth security state PKCE token rotation "
        "refresh token expiration secret storage"
    ),
    "agent_capabilities": (
        "OAuth API access authorized operations "
        "automation applications user resources"
    ),
    "human_intervention": (
        "OAuth interactive user consent administrator "
        "approval human authorization installation"
    ),
    "limitations": (
        "OAuth API limitations restricted scopes "
        "rate limits application restrictions"
    ),
    "setup_effort": (
        "OAuth application setup prerequisites "
        "configuration steps development requirements"
    ),
    "approval_timeline": (
        "application review approval processing time "
        "verification business days review duration"
    ),
}

CATEGORY_PRIORITY = (
    "app_registration",
    "oauth_flow",
    "permissions",
    "approval",
    "security",
    "redirect_uri",
    "agent_capabilities",
    "human_intervention",
    "limitations",
    "setup_effort",
    "approval_timeline",
)


# ============================================================
# Exceptions
# ============================================================

class WorkflowError(Exception):
    """Base workflow exception."""


class WorkflowAuthorizationError(WorkflowError):
    """Research authorization is invalid."""


class WorkflowCompatibilityError(WorkflowError):
    """Required component interface is unavailable."""


class WorkflowEvidenceError(WorkflowError):
    """Evidence is missing or invalid."""


# ============================================================
# General helpers
# ============================================================

def elapsed(started: float) -> float:

    return round(time.monotonic() - started, 4)


def as_list(value) -> list:

    return value if isinstance(value, list) else []


def as_dict(value) -> dict:

    return value if isinstance(value, dict) else {}


def safe_int(value) -> int:

    if isinstance(value, bool):
        return 0

    if isinstance(value, int) and value >= 0:
        return value

    return 0


def parse_timestamp(value):

    if not isinstance(value, str):
        return None

    try:

        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            return None

        return parsed.astimezone(timezone.utc)

    except (TypeError, ValueError):

        return None


def is_active_expiry(value) -> bool:

    parsed = parse_timestamp(value)

    return bool(
        parsed is not None
        and parsed > datetime.now(timezone.utc)
    )


def combine_updates(
    state: ResearchState,
    *updates: dict,
) -> ResearchState:

    result = dict(state)

    for update in updates:
        result.update(update)

    return result


# ============================================================
# Component compatibility adapter
# ============================================================

def call_component(
    function,
    *args,
    required_keywords=(),
    **kwargs,
):

    """
    Allows optional diagnostics parameters to differ
    between compatible component versions.

    Security-critical parameters must never be silently
    discarded.
    """

    signature = inspect.signature(function)

    parameters = signature.parameters

    accepts_kwargs = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )

    for key in required_keywords:

        if key not in parameters and not accepts_kwargs:

            raise WorkflowCompatibilityError(
                f"{function.__name__} must support {key}"
            )

    if accepts_kwargs:

        accepted = kwargs

    else:

        accepted = {
            key: value
            for key, value in kwargs.items()
            if key in parameters
        }

    return function(*args, **accepted)


# ============================================================
# Diagnostics helpers
# ============================================================

def trace_update(
    state,
    node,
    status,
    message,
    started=None,
    metrics=None,
):

    return append_workflow_trace(
        state,
        node,
        status,
        message,
        duration_seconds=(
            elapsed(started)
            if started is not None
            else None
        ),
        metrics=metrics,
    )


def error_update(
    state,
    node,
    code,
    message,
    *,
    recoverable=True,
    retryable=False,
    severity="error",
):

    return append_research_error(
        state,
        node=node,
        code=code,
        message=message,
        severity=severity,
        recoverable=recoverable,
        retryable=retryable,
    )


def failed_node(
    state,
    node,
    code,
    message,
    started,
    *,
    recoverable=False,
):

    errors = error_update(
        state,
        node,
        code,
        message,
        recoverable=recoverable,
    )

    updated = combine_updates(state, errors)

    trace = trace_update(
        updated,
        node,
        "failed",
        message,
        started,
    )

    return {
        **errors,
        **trace,
    }


def authorization_failure(
    state,
    node,
    started,
):

    cleared = invalidate_session_authorization(
        state,
        status="denied",
        reason="Research authorization could not be validated",
    )

    updated = combine_updates(state, cleared)

    errors = error_update(
        updated,
        node,
        "AUTHORIZATION_FAILED",
        "Research authorization could not be validated",
        recoverable=False,
        severity="critical",
    )

    updated.update(errors)

    trace = trace_update(
        updated,
        node,
        "blocked",
        "Research stopped by authorization policy",
        started,
    )

    return {
        **cleared,
        **errors,
        **trace,
    }


# ============================================================
# Authorization helpers
# ============================================================

def require_workflow_authorization(
    state: ResearchState,
) -> str | None:

    """
    Validate trusted internal authorization context.

    This does not authenticate a bearer token.

    The API/service layer must authenticate the session
    before marking it validated.
    """

    if state.get("publication_safe"):

        if (
            state.get("session_id") is not None
            or state.get("session_enabled")
            or state.get("allow_session_sources")
        ):

            raise WorkflowAuthorizationError(
                "Publication research contains session context"
            )

        return None

    session_id = state.get("session_id")

    if session_id is None:
        return None

    if not can_use_session_sources(state):

        raise WorkflowAuthorizationError(
            "Session authorization is unavailable"
        )

    return get_authorized_session_id(state)


def evidence_identity(item: dict) -> tuple:

    return (
        item.get("storage_scope"),
        str(item.get("id", item.get("chunk_id", ""))),
        item.get("source_url"),
        item.get("chunk_index"),
    )


def validate_active_evidence(
    state: ResearchState,
    evidence: list[dict],
) -> None:

    """
    Revalidate evidence metadata and active source approvals.

    Private evidence must still exist in the authorized
    session's active database view.

    Database query helpers enforce:
    - Session ownership
    - Active approval
    - Approval expiration
    - Approval generation
    - Chunk expiration
    """

    session_id = require_workflow_authorization(state)

    validate_evidence_policy(state, evidence)

    private_evidence = []

    for item in evidence:

        url = normalize_source_url(item["source_url"])

        if item["trust_status"] == "official":

            if not is_curated_official_source(
                state["provider"],
                url,
            ):

                raise WorkflowAuthorizationError(
                    "Official source policy has changed"
                )

            original_url = item.get(
                "original_source_url"
            )

            if original_url and not is_curated_official_source(
                state["provider"],
                original_url,
            ):

                raise WorkflowAuthorizationError(
                    "Original source is no longer official"
                )

            if session_id is not None:

                classification = classify_source(
                    state["provider"],
                    url,
                    session_id=session_id,
                    resolve_dns=False,
                )

                if classification.get(
                    "trust_status"
                ) != "official":

                    raise WorkflowAuthorizationError(
                        "Official evidence is not eligible"
                    )

        elif item["trust_status"] == "user_confirmed":

            private_evidence.append(item)

        else:

            raise WorkflowAuthorizationError(
                "Unsupported evidence trust status"
            )

    if not private_evidence:
        return

    if session_id is None:

        raise WorkflowAuthorizationError(
            "Private evidence requires an authorized session"
        )

    active_chunks = load_session_document_chunks(
        state["provider"],
        session_id,
        include_embedding=False,
    )

    active_map = {
        str(item["id"]): item
        for item in active_chunks
    }

    for item in private_evidence:

        active = active_map.get(str(item.get("id")))

        if active is None:

            raise WorkflowAuthorizationError(
                "Private evidence is no longer active"
            )

        if (
            active.get("source_url")
            != item.get("source_url")
            or active.get("content")
            != item.get("content")
            or active.get("retrieved_at")
            != item.get("retrieved_at")
        ):

            raise WorkflowAuthorizationError(
                "Private evidence changed during research"
            )

        decision = get_source_decision(
            state["provider"],
            item["source_url"],
            session_id,
        )

        if not decision:

            raise WorkflowAuthorizationError(
                "Source approval is unavailable"
            )

        if (
            decision.get("trust_status") != "user_confirmed"
            or not decision.get("active")
            or not is_active_expiry(
                decision.get("expires_at")
            )
        ):

            raise WorkflowAuthorizationError(
                "Source approval is no longer active"
            )

        generation = (
            item.get("approval_confirmed_at")
            or item.get("approval_generation")
        )

        if not generation:

            raise WorkflowAuthorizationError(
                "Evidence approval generation is missing"
            )

        if generation != decision.get("confirmed_at"):

            raise WorkflowAuthorizationError(
                "Source approval generation changed"
            )


# ============================================================
# Evidence preparation
# ============================================================

def extract_retrieval_results(result) -> tuple:

    if isinstance(result, list):

        return result, {}

    if isinstance(result, dict):

        for key in (
            "results",
            "evidence",
            "documents",
            "chunks",
        ):

            if isinstance(result.get(key), list):

                return (
                    result[key],
                    as_dict(result.get("diagnostics")),
                )

    raise WorkflowCompatibilityError(
        "Unsupported retrieval response"
    )


def prepare_evidence(
    state,
    documents,
    *,
    existing=None,
    category=None,
    max_evidence=MAX_FULL_GUIDE_EVIDENCE,
):

    """
    Preserve existing source IDs during recovery.

    Changing an existing source ID would invalidate
    previously verified claim citations.
    """

    evidence = deepcopy(existing or [])

    identities = {
        evidence_identity(item): item
        for item in evidence
    }

    used_source_ids = {
        item.get("source_id")
        for item in evidence
    }

    next_source_number = 1

    for raw in documents:

        if not isinstance(raw, dict):
            continue

        item = deepcopy(raw)

        if not item.get("content"):
            continue

        if item.get("provider") != state["provider"]:
            continue

        if not item.get("source_url"):
            continue

        # Never infer official status from missing metadata.

        if item.get("trust_status") not in (
            "official",
            "user_confirmed",
        ):
            continue

        categories = as_list(
            item.get("retrieval_categories")
        ).copy()

        if item.get("retrieval_category"):

            categories.append(
                item["retrieval_category"]
            )

        if category:
            categories.append(category)

        categories = list(dict.fromkeys(
            value for value in categories
            if isinstance(value, str)
            and value in RESEARCH_CATEGORIES
        ))

        item["retrieval_categories"] = categories

        if category:
            item["retrieval_category"] = category

        identity = evidence_identity(item)

        if identity in identities:

            current = identities[identity]

            current["retrieval_categories"] = list(
                dict.fromkeys(
                    as_list(
                        current.get("retrieval_categories")
                    ) + categories
                )
            )

            continue

        if len(evidence) >= max_evidence:
            break

        while f"S{next_source_number}" in used_source_ids:

            next_source_number += 1

        source_id = f"S{next_source_number}"

        item["source_id"] = source_id

        used_source_ids.add(source_id)

        # Remove internal fields that are not needed by
        # research or verification agents.

        for key in (
            "embedding",
            "session_id",
            "session_hash",
            "session_token",
            "approved_source_id",
        ):

            item.pop(key, None)

        validate_evidence_policy(state, [item])

        identities[identity] = item

        evidence.append(item)

    return evidence


def make_source_map(evidence):

    source_map = {}

    for item in evidence:

        source_id = item.get("source_id")

        if not source_id:

            raise WorkflowEvidenceError(
                "Evidence source ID is missing"
            )

        if source_id in source_map:

            raise WorkflowEvidenceError(
                "Duplicate evidence source ID"
            )

        source_map[source_id] = item

    return source_map


# ============================================================
# Retrieval adapters
# ============================================================

def retrieve_query(
    state,
    query,
    *,
    top_k=4,
):

    session_id = require_workflow_authorization(state)

    required = []

    if session_id is not None:
        required.append("session_id")

    if state.get("publication_safe"):
        required.append("publication_safe")

    result = call_component(
        retrieve_documents,
        state["provider"],
        query,
        top_k=top_k,
        session_id=session_id,
        publication_safe=state.get(
            "publication_safe", False
        ),
        min_similarity=DEFAULT_MIN_SIMILARITY,
        required_keywords=required,
    )

    documents, diagnostics = extract_retrieval_results(
        result
    )

    return documents, diagnostics


def retrieve_category_evidence(
    state,
    category,
    *,
    top_k=3,
):

    if category not in CATEGORY_QUERIES:

        raise WorkflowEvidenceError(
            "Unknown retrieval category"
        )

    category_function = getattr(
        retrieval_module,
        "retrieve_category",
        None,
    )

    if category_function is None:

        return retrieve_query(
            state,
            CATEGORY_QUERIES[category],
            top_k=top_k,
        )

    session_id = require_workflow_authorization(state)

    required = []

    if session_id is not None:
        required.append("session_id")

    if state.get("publication_safe"):
        required.append("publication_safe")

    result = call_component(
        category_function,
        state["provider"],
        category,
        top_k=top_k,
        session_id=session_id,
        publication_safe=state.get(
            "publication_safe", False
        ),
        min_similarity=DEFAULT_MIN_SIMILARITY,
        required_keywords=required,
    )

    return extract_retrieval_results(result)


# ============================================================
# Node 1 - Initialize
# ============================================================

def initialize_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        init_db()

        # Preserve compatibility with older research_service
        # calls that provide only the original state fields.

        defaults = create_research_state(
            provider=state["provider"],
            question=state["question"],
            force_refresh=state.get(
                "force_refresh", False
            ),
            session_id=state.get("session_id"),
            publication_safe=state.get(
                "publication_safe", False
            ),
            research_mode=state.get("research_mode"),
            research_purpose=state.get(
                "research_purpose", "live_research"
            ),
            requested_categories=state.get(
                "requested_categories"
            ),
            max_recovery_attempts=state.get(
                "max_recovery_attempts", 2
            ),
        )

        # Only preserve explicitly supported request fields.
        # Do not reuse evidence or drafts from a previous run.

        defaults["errors"] = as_list(
            state.get("errors")
        ).copy()

        defaults["trace"] = as_list(
            state.get("trace")
        ).copy()

        if state.get("research_id"):

            defaults["research_id"] = state["research_id"]

        # Trusted internal authorization supplied by
        # the service layer.

        if (
            defaults.get("session_id")
            and not defaults["publication_safe"]
        ):

            defaults["authorization"] = deepcopy(
                state.get(
                    "authorization",
                    defaults["authorization"],
                )
            )

            defaults["session_enabled"] = (
                state.get("session_enabled") is True
            )

            defaults["allow_session_sources"] = (
                state.get("allow_session_sources") is True
            )

        defaults["workflow_status"] = "running"

        trace = trace_update(
            defaults,
            "initialize",
            "completed",
            "Research state initialized",
            started,
        )

        return {
            **defaults,
            **trace,
        }

    except Exception:

        return failed_node(
            state,
            "initialize",
            "INITIALIZATION_FAILED",
            "Research initialization failed",
            started,
        )


# ============================================================
# Node 2 - Authorize
# ============================================================

def authorize_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        validate_research_state(state)

        session_id = require_workflow_authorization(state)

        provider = normalize_provider_name(
            state["provider"]
        )

        shared_count = count_shared_document_chunks(
            provider,
            official_only=True,
        )

        session_count = 0

        if session_id is not None:

            session_count = count_session_document_chunks(
                provider,
                session_id,
            )

        updates = {
            "provider": provider,

            "shared_indexed_chunks": shared_count,
            "session_indexed_chunks": session_count,

            "indexed_chunks": (
                shared_count + session_count
            ),
        }

        updated = combine_updates(state, updates)

        trace = trace_update(
            updated,
            "authorize",
            "completed",
            "Research access policy validated",
            started,
            {
                "shared_chunks": shared_count,
                "session_chunks": session_count,
            },
        )

        return {
            **updates,
            **trace,
        }

    except Exception:

        return authorization_failure(
            state,
            "authorize",
            started,
        )


# ============================================================
# Node 3 - Discover
# ============================================================

def discover_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        session_id = require_workflow_authorization(state)

        should_search = (
            state.get("force_refresh", False)
            or state.get("indexed_chunks", 0) == 0
        )

        discovery = discover_sources(
            state["provider"],
            max_sources=8,
            session_id=session_id,
            search_enabled=should_search,
        )

        resolution = resolve_sources(
            state["provider"],
            session_id=session_id,
            discovery_result=discovery,
            include_discovery=False,
            include_registered=True,
            include_fallback=True,
            include_confirmed=session_id is not None,
            resolve_dns=False,
            max_shared_sources=8,
            max_session_sources=(
                10 if session_id is not None else 0
            ),
        )

        official = as_list(
            resolution.get("shared_sources")
        )

        confirmed = as_list(
            resolution.get("session_sources")
        )

        pending = as_list(
            resolution.get("unconfirmed_candidates")
        )[:MAX_SOURCE_CANDIDATES]

        blocked = as_list(
            discovery.get("blocked_candidates")
        )[:MAX_SOURCE_CANDIDATES]

        rejected = [
            item
            for item in as_list(
                resolution.get("excluded_sources")
            )
            if item.get("trust_status") == "rejected"
        ]

        confirmation = build_source_confirmation_state(
            official_sources=official,
            confirmed_sources=confirmed,
            unconfirmed_candidates=pending,
            rejected_sources=rejected,
            publication_safe=state.get(
                "publication_safe", False
            ),
            session_authorized=session_id is not None,
        )

        updates = {
            "official_sources": official,
            "confirmed_sources": confirmed,

            "discovered_sources": official + confirmed,
            "eligible_sources": official + confirmed,

            "unconfirmed_candidates": pending,
            "blocked_sources": blocked,
            "rejected_sources": rejected,

            "source_confirmation": confirmation,

            "source_confirmation_required": (
                confirmation["required"]
            ),

            "has_unconfirmed_candidates": bool(pending),

            "discovery_status": resolution.get(
                "status", "unknown"
            ),

            "discovery_diagnostics": {
                "search_enabled": should_search,

                "official_count": len(official),
                "confirmed_count": len(confirmed),
                "unconfirmed_count": len(pending),
                "blocked_count": len(blocked),

                "search_error_count": len(
                    as_list(discovery.get("errors"))
                ),
            },
        }

        updated = combine_updates(state, updates)

        trace = trace_update(
            updated,
            "discover",
            "completed",
            "Documentation sources resolved",
            started,
            {
                "official_sources": len(official),
                "confirmed_sources": len(confirmed),
                "unconfirmed_candidates": len(pending),
            },
        )

        return {
            **updates,
            **trace,
        }

    except WorkflowAuthorizationError:

        return authorization_failure(
            state,
            "discover",
            started,
        )

    except Exception:

        # Existing authorized cached evidence may still
        # allow research to continue.

        return {
            "discovery_status": "failed",

            **failed_node(
                state,
                "discover",
                "DISCOVERY_FAILED",
                "Source discovery failed",
                started,
                recoverable=True,
            ),
        }


# ============================================================
# Node 4 - Source confirmation
# ============================================================

def confirmation_node(state: ResearchState) -> dict:

    started = time.monotonic()

    updates = {
        "workflow_status": "awaiting_confirmation",
        "source_confirmation_required": True,

        "publication_eligible": False,

        "publication_blockers": [
            "Source confirmation is required"
        ],
    }

    updated = combine_updates(state, updates)

    trace = trace_update(
        updated,
        "confirmation",
        "blocked",
        "User confirmation is required before ingestion",
        started,
    )

    return {
        **updates,
        **trace,
    }


# ============================================================
# Node 5 - Secure ingestion
# ============================================================

def ingest_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        session_id = require_workflow_authorization(state)

        urls = [
            item["url"]
            for item in state.get("eligible_sources", [])
            if item.get("eligible_for_research") is True
            and item.get("url")
        ]

        required = []

        if session_id is not None:
            required.append("session_id")

        result = call_component(
            ingest_provider,
            state["provider"],
            discovered_urls=urls,
            session_id=session_id,
            force_refresh=state.get(
                "force_refresh", False
            ),
            required_keywords=required,
        )

        result = as_dict(result)

        shared_count = count_shared_document_chunks(
            state["provider"],
            official_only=True,
        )

        session_count = 0

        if session_id is not None:

            session_count = count_session_document_chunks(
                state["provider"],
                session_id,
            )

        results = as_list(result.get("results"))

        failed_count = sum(
            1 for item in results
            if item.get("status") in (
                "failed", "error", "blocked"
            )
        )

        cached_count = sum(
            1 for item in results
            if item.get("cache_hit") is True
            or item.get("status") in (
                "cached", "reused", "cache_hit"
            )
        )

        diagnostics = {
            "status": result.get("status", "unknown"),

            "attempted_sources": len(results),
            "failed_sources": failed_count,
            "cached_sources": cached_count,

            "shared_chunks": shared_count,
            "session_chunks": session_count,

            "total_chunks": shared_count + session_count,

            "force_refresh": state.get(
                "force_refresh", False
            ),

            "duration_seconds": elapsed(started),

            "results": [
                {
                    "status": item.get("status"),
                    "trust_status": item.get("trust_status"),
                    "storage_scope": item.get("storage_scope"),
                    "chunks": safe_int(
                        item.get(
                            "chunks",
                            item.get("stored_chunks", 0),
                        )
                    ),
                    "cache_hit": (
                        item.get("cache_hit") is True
                    ),
                }
                for item in results
                if isinstance(item, dict)
            ],
        }

        updates = {
            "ingestion_status": diagnostics["status"],
            "ingestion_diagnostics": diagnostics,

            "shared_indexed_chunks": shared_count,
            "session_indexed_chunks": session_count,

            "indexed_chunks": (
                shared_count + session_count
            ),
        }

        updated = combine_updates(state, updates)

        if failed_count or result.get("status") in (
            "partial", "failed"
        ):

            errors = error_update(
                updated,
                "ingest",
                "INGESTION_PARTIAL",
                "Some documentation could not be indexed",
                recoverable=True,
                retryable=True,
                severity="warning",
            )

            updates.update(errors)
            updated.update(errors)

        trace = trace_update(
            updated,
            "ingest",
            "partial" if failed_count else "completed",
            "Document ingestion and cache checks finished",
            started,
            {
                "indexed_chunks": shared_count + session_count,
                "shared_chunks": shared_count,
                "session_chunks": session_count,
                "failed_sources": failed_count,
                "cached_sources": cached_count,
            },
        )

        return {
            **updates,
            **trace,
        }

    except WorkflowAuthorizationError:

        return authorization_failure(
            state,
            "ingest",
            started,
        )

    except Exception:

        return {
            "ingestion_status": "failed",

            **failed_node(
                state,
                "ingest",
                "INGESTION_FAILED",
                "Document ingestion failed",
                started,
                recoverable=True,
            ),
        }


# ============================================================
# Node 6 - Retrieve evidence
# ============================================================

def retrieve_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        require_workflow_authorization(state)

        evidence = []
        category_diagnostics = {}
        failed_categories = []

        full_guide = (
            state.get("research_mode") == "full_guide"
        )

        if full_guide:

            categories = state.get(
                "requested_categories",
                list(RESEARCH_CATEGORIES),
            )

            ordered = [
                category
                for category in CATEGORY_PRIORITY
                if category in categories
            ]

            for category in ordered:

                try:

                    documents, diagnostics = (
                        retrieve_category_evidence(
                            state,
                            category,
                            top_k=2,
                        )
                    )

                    evidence = prepare_evidence(
                        state,
                        documents,
                        existing=evidence,
                        category=category,
                        max_evidence=MAX_FULL_GUIDE_EVIDENCE,
                    )

                    category_diagnostics[category] = {
                        "returned_chunks": len(documents),
                    }

                except WorkflowAuthorizationError:

                    raise

                except Exception:

                    failed_categories.append(category)

            # Retrieve against the original question as well.

            try:

                documents, _ = retrieve_query(
                    state,
                    state["question"],
                    top_k=4,
                )

                evidence = prepare_evidence(
                    state,
                    documents,
                    existing=evidence,
                    max_evidence=MAX_FULL_GUIDE_EVIDENCE,
                )

            except WorkflowAuthorizationError:

                raise

            except Exception:

                failed_categories.append("general_query")

        else:

            documents, _ = retrieve_query(
                state,
                state["question"],
                top_k=MAX_FOCUSED_EVIDENCE,
            )

            evidence = prepare_evidence(
                state,
                documents,
                max_evidence=MAX_FOCUSED_EVIDENCE,
            )

        validate_active_evidence(state, evidence)

        summary = summarize_evidence(evidence)

        coverage = calculate_category_coverage(
            evidence,
            [],
            state.get("requested_categories", []),
            (
                list(REQUIRED_GUIDE_CATEGORIES)
                if full_guide else []
            ),
        )

        updates = {
            "evidence": evidence,

            "evidence_summary": summary,

            "contains_session_evidence": (
                summary["has_session_evidence"]
            ),

            "category_coverage": coverage,

            "missing_categories": (
                coverage["missing_retrieval_categories"]
            ),

            "retrieval_status": (
                "partial" if failed_categories
                else "success" if evidence
                else "insufficient_evidence"
            ),

            "retrieval_diagnostics": {
                "returned_chunks": len(evidence),

                "shared_results": summary["official_chunks"],
                "session_results": summary["session_chunks"],

                "unique_sources": summary["unique_sources"],

                "category_diagnostics": category_diagnostics,

                "failed_categories": failed_categories,

                "minimum_similarity": DEFAULT_MIN_SIMILARITY,

                "publication_safe": state.get(
                    "publication_safe", False
                ),

                "session_enabled": can_use_session_sources(
                    state
                ),

                "duration_seconds": elapsed(started),
            },
        }

        updated = combine_updates(state, updates)

        if failed_categories:

            errors = error_update(
                updated,
                "retrieve",
                "CATEGORY_RETRIEVAL_PARTIAL",
                "Some research categories could not be retrieved",
                recoverable=True,
                severity="warning",
            )

            updates.update(errors)
            updated.update(errors)

        trace = trace_update(
            updated,
            "retrieve",
            "partial" if failed_categories else "completed",
            "Authorized evidence retrieval finished",
            started,
            {
                "retrieved_chunks": len(evidence),
                "shared_chunks": summary["official_chunks"],
                "session_chunks": summary["session_chunks"],
            },
        )

        return {
            **updates,
            **trace,
        }

    except WorkflowAuthorizationError:

        return authorization_failure(
            state,
            "retrieve",
            started,
        )

    except Exception:

        return {
            "evidence": [],
            "retrieval_status": "failed",

            **failed_node(
                state,
                "retrieve",
                "RETRIEVAL_FAILED",
                "Evidence retrieval failed",
                started,
            ),
        }


# ============================================================
# Node 7 - Research agent
# ============================================================

def research_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        evidence = state.get("evidence", [])

        if not evidence:

            raise WorkflowEvidenceError(
                "Research requires evidence"
            )

        validate_active_evidence(state, evidence)

        draft = generate_research(
            state["provider"],
            state["question"],
            evidence,
        )

        if not isinstance(draft, dict):

            raise WorkflowEvidenceError(
                "Research agent returned an invalid draft"
            )

        # The model cannot decide authorization policy.

        draft["provider"] = state["provider"]

        draft["claims"] = as_list(
            draft.get("claims")
        )[:MAX_REPORT_CLAIMS]

        updates = {
            "draft": draft,

            "unanswered_questions": as_list(
                draft.get("unanswered_questions")
            ),
        }

        updated = combine_updates(state, updates)

        trace = trace_update(
            updated,
            "research",
            "completed",
            "Evidence-grounded research draft generated",
            started,
            {
                "total_claims": len(draft["claims"]),
            },
        )

        return {
            **updates,
            **trace,
        }

    except WorkflowAuthorizationError:

        return authorization_failure(
            state,
            "research",
            started,
        )

    except Exception:

        return {
            "draft": {},

            **failed_node(
                state,
                "research",
                "RESEARCH_FAILED",
                "Research draft generation failed",
                started,
                recoverable=True,
            ),
        }


# ============================================================
# Verification helpers
# ============================================================

def verify_draft_claims(
    state,
    claims,
    evidence,
):

    validate_active_evidence(state, evidence)

    if not claims:
        return []

    source_map = make_source_map(evidence)

    verified = verify_claims(claims, evidence)

    if not isinstance(verified, list):

        raise WorkflowEvidenceError(
            "Verification agent returned invalid results"
        )

    if len(verified) != len(claims):

        raise WorkflowEvidenceError(
            "Verification result count does not match claims"
        )

    result = []

    for claim in verified:

        if not isinstance(claim, dict):
            continue

        item = deepcopy(claim)

        if item.get("status") == "SUPPORTED":

            valid, reason = validate_claim_evidence(
                item,
                source_map,
            )

            if not valid:

                item["status"] = "UNVERIFIED"

                item["reason"] = (
                    "Deterministic citation validation failed"
                )

        if item.get("status") not in (
            "SUPPORTED",
            "PARTIALLY_SUPPORTED",
            "UNVERIFIED",
            "CONTRADICTED",
        ):

            item["status"] = "UNVERIFIED"

            item["reason"] = (
                "Unknown verification status"
            )

        result.append(item)

    return result


# ============================================================
# Node 8 - Verify claims
# ============================================================

def verify_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        claims = as_list(
            state.get("draft", {}).get("claims")
        )

        evidence = state.get("evidence", [])

        verified = verify_draft_claims(
            state,
            claims,
            evidence,
        )

        summary = summarize_verification(verified)

        coverage = calculate_category_coverage(
            evidence,
            verified,
            state.get("requested_categories", []),
            (
                list(REQUIRED_GUIDE_CATEGORIES)
                if state.get("research_mode") == "full_guide"
                else []
            ),
        )

        updates = {
            "verified_claims": verified,

            "verification_summary": summary,

            "verification_status": (
                "success" if verified
                else "insufficient_evidence"
            ),

            "category_coverage": coverage,

            "missing_categories": (
                coverage["missing_verified_categories"]
            ),
        }

        updated = combine_updates(state, updates)

        trace = trace_update(
            updated,
            "verify",
            "completed",
            "Claim verification finished",
            started,
            {
                "total_claims": summary["total_claims"],
                "supported_claims": summary["supported_claims"],
                "support_rate": summary["support_rate"],
            },
        )

        return {
            **updates,
            **trace,
        }

    except WorkflowAuthorizationError:

        return authorization_failure(
            state,
            "verify",
            started,
        )

    except Exception:

        return {
            "verified_claims": [],
            "verification_status": "failed",

            **failed_node(
                state,
                "verify",
                "VERIFICATION_FAILED",
                "Claim verification failed",
                started,
                recoverable=True,
            ),
        }


# ============================================================
# Recovery helpers
# ============================================================

def get_missing_required_categories(
    state: ResearchState,
) -> list[str]:

    if state.get("research_mode") != "full_guide":
        return []

    supported_categories = {
        claim.get("category")
        for claim in state.get("verified_claims", [])
        if claim.get("status") == "SUPPORTED"
    }

    return [
        category
        for category in REQUIRED_GUIDE_CATEGORIES
        if category not in supported_categories
    ]


def choose_recovery_category(state):

    missing = get_missing_required_categories(state)

    if not missing:
        return None

    history = state.get("recovery_history", [])

    attempt_counts = {
        category: sum(
            1 for item in history
            if item.get("category") == category
        )
        for category in missing
    }

    return min(
        missing,
        key=lambda category: (
            attempt_counts[category],
            CATEGORY_PRIORITY.index(category),
        ),
    )


def merge_verified_claims(existing, additional):

    merged = deepcopy(existing)

    identities = {
        (
            item.get("category"),
            str(item.get("statement", "")).strip(),
        ): index
        for index, item in enumerate(merged)
    }

    for claim in additional:

        if claim.get("status") != "SUPPORTED":
            continue

        key = (
            claim.get("category"),
            str(claim.get("statement", "")).strip(),
        )

        if key in identities:

            index = identities[key]

            if merged[index].get("status") != "SUPPORTED":

                merged[index] = deepcopy(claim)

            continue

        if len(merged) >= MAX_REPORT_CLAIMS:
            break

        identities[key] = len(merged)

        merged.append(deepcopy(claim))

    return merged


# ============================================================
# Node 9 - Targeted recovery
# ============================================================

def recovery_node(state: ResearchState) -> dict:

    started = time.monotonic()

    category = choose_recovery_category(state)

    if category is None:

        return trace_update(
            state,
            "recovery",
            "skipped",
            "Required categories are already covered",
            started,
        )

    attempt = safe_int(
        state.get("recovery_attempts")
    ) + 1

    history = deepcopy(
        state.get("recovery_history", [])
    )

    try:

        validate_active_evidence(
            state,
            state.get("evidence", []),
        )

        documents, _ = retrieve_category_evidence(
            state,
            category,
            top_k=MAX_RECOVERY_EVIDENCE,
        )

        evidence = prepare_evidence(
            state,
            documents,
            existing=state.get("evidence", []),
            category=category,
            max_evidence=(
                MAX_FULL_GUIDE_EVIDENCE
                + MAX_RECOVERY_ATTEMPTS
                * MAX_RECOVERY_EVIDENCE
            ),
        )

        target_evidence = [
            item
            for item in evidence
            if category in as_list(
                item.get("retrieval_categories")
            )
        ][:MAX_RECOVERY_EVIDENCE]

        validate_active_evidence(
            state,
            target_evidence,
        )

        if not target_evidence:

            raise WorkflowEvidenceError(
                "Recovery evidence is unavailable"
            )

        question = (
            f"[CATEGORY:{category}] "
            f"Research only the {category.replace('_', ' ')} "
            f"requirements for {state['provider']}. "
            "Return atomic claims supported by the supplied "
            "documentation. Preserve exact source IDs and "
            "contiguous quotations. Do not infer missing facts."
        )

        draft = generate_research(
            state["provider"],
            question,
            target_evidence,
        )

        claims = [
            claim
            for claim in as_list(draft.get("claims"))
            if claim.get("category") == category
        ]

        verified = verify_draft_claims(
            state,
            claims,
            target_evidence,
        )

        supported = [
            claim
            for claim in verified
            if claim.get("status") == "SUPPORTED"
        ]

        merged = merge_verified_claims(
            state.get("verified_claims", []),
            supported,
        )

        # Keep new evidence only when recovery produces
        # supported claims.

        final_evidence = (
            evidence
            if supported
            else state.get("evidence", [])
        )

        coverage = calculate_category_coverage(
            final_evidence,
            merged,
            state.get("requested_categories", []),
            list(REQUIRED_GUIDE_CATEGORIES),
        )

        history.append({
            "attempt": attempt,
            "category": category,

            "status": (
                "supported" if supported
                else "insufficient_evidence"
            ),

            "supported_claims": len(supported),
            "retrieved_chunks": len(target_evidence),

            "duration_seconds": elapsed(started),
            "timestamp": utc_now_iso(),
        })

        updates = {
            "recovery_attempts": attempt,
            "recovery_history": history,

            "evidence": final_evidence,
            "verified_claims": merged,

            "evidence_summary": summarize_evidence(
                final_evidence
            ),

            "verification_summary": summarize_verification(
                merged
            ),

            "category_coverage": coverage,

            "missing_categories": (
                coverage["missing_verified_categories"]
            ),
        }

        updated = combine_updates(state, updates)

        trace = trace_update(
            updated,
            "recovery",
            "completed" if supported else "partial",
            f"Targeted recovery attempted for {category}",
            started,
            {
                "recovery_attempts": attempt,
                "supported_claims": len(supported),
            },
        )

        return {
            **updates,
            **trace,
        }

    except WorkflowAuthorizationError:

        return authorization_failure(
            state,
            "recovery",
            started,
        )

    except Exception:

        history.append({
            "attempt": attempt,
            "category": category,
            "status": "failed",
            "timestamp": utc_now_iso(),
            "duration_seconds": elapsed(started),
        })

        return {
            "recovery_attempts": attempt,
            "recovery_history": history,

            **failed_node(
                state,
                "recovery",
                "RECOVERY_FAILED",
                "Targeted category recovery failed",
                started,
                recoverable=True,
            ),
        }


# ============================================================
# Node 10 - Final authorization revalidation
# ============================================================

def revalidate_node(state: ResearchState) -> dict:

    started = time.monotonic()

    if state.get("workflow_status") == "failed":

        return trace_update(
            state,
            "revalidate",
            "skipped",
            "Research has already failed",
            started,
        )

    try:

        require_workflow_authorization(state)

        evidence = state.get("evidence", [])

        validate_active_evidence(state, evidence)

        source_map = make_source_map(evidence)

        verified = deepcopy(
            state.get("verified_claims", [])
        )

        for claim in verified:

            if claim.get("status") != "SUPPORTED":
                continue

            valid, _ = validate_claim_evidence(
                claim,
                source_map,
            )

            if not valid:

                claim["status"] = "UNVERIFIED"

                claim["reason"] = (
                    "Final citation validation failed"
                )

        authorization = dict(
            state.get("authorization", {})
        )

        authorization["last_revalidated_at"] = (
            utc_now_iso()
        )

        updates = {
            "authorization": authorization,
            "verified_claims": verified,
        }

        updated = combine_updates(state, updates)

        derived = refresh_derived_state(updated)

        updates.update(derived)
        updated.update(derived)

        trace = trace_update(
            updated,
            "revalidate",
            "completed",
            "Final evidence authorization checks passed",
            started,
        )

        return {
            **updates,
            **trace,
        }

    except Exception:

        return authorization_failure(
            state,
            "revalidate",
            started,
        )


# ============================================================
# Report helpers
# ============================================================

def determine_report_status(state):

    if state.get("workflow_status") == "failed":

        return "failed"

    if state.get("workflow_status") == "awaiting_confirmation":

        return "source_confirmation_required"

    evidence = state.get("evidence", [])
    claims = state.get("verified_claims", [])

    summary = summarize_verification(claims)

    if not evidence:

        if (
            state.get("has_unconfirmed_candidates")
            and not state.get("publication_safe")
        ):

            return "source_confirmation_required"

        return "insufficient_evidence"

    if summary["supported_claims"] == 0:

        if state.get("errors"):

            return "failed"

        return "insufficient_evidence"

    if (
        summary["supported_claims"]
        != summary["total_claims"]
        or state.get("errors")
        or get_missing_required_categories(state)
        or state.get("unanswered_questions")
    ):

        return "partial"

    if state.get("research_mode") == "full_guide":

        coverage = state.get("category_coverage", {})

        if coverage.get("missing_verified_categories"):

            return "partial"

    return "completed"


def get_supported_statements(
    claims,
    category,
):

    return [
        claim["statement"]
        for claim in claims
        if claim.get("status") == "SUPPORTED"
        and claim.get("category") == category
        and isinstance(claim.get("statement"), str)
    ]


def build_unanswered_questions(state):

    questions = list(
        state.get("unanswered_questions", [])
    )

    if state.get("research_mode") == "full_guide":

        coverage = state.get("category_coverage", {})

        for category in coverage.get(
            "missing_verified_categories", []
        ):

            questions.append(
                "Insufficient verified evidence for "
                f"{category.replace('_', ' ')}."
            )

        claims = state.get("verified_claims", [])

        if not get_supported_statements(
            claims,
            "setup_effort",
        ):

            questions.append(
                "Exact engineering setup effort is unknown."
            )

        if not get_supported_statements(
            claims,
            "approval_timeline",
        ):

            questions.append(
                "Provider approval duration is unknown."
            )

    return list(dict.fromkeys(
        question
        for question in questions
        if isinstance(question, str) and question.strip()
    ))


# ============================================================
# Report serialization
# ============================================================

def serialize_source(item):

    """
    Explicit allowlist.

    Never return embeddings, session credentials,
    database approval IDs or raw internal state.
    """

    allowed = (
        "id",
        "source_id",
        "provider",
        "title",
        "source_url",
        "content",
        "score",
        "similarity_score",
        "ranking_score",
        "retrieved_at",
        "verified_at",
        "trust_status",
        "storage_scope",
        "official",
        "publication_eligible",
        "expires_at",
        "retrieval_category",
        "retrieval_categories",
        "original_source_url",
    )

    return {
        key: deepcopy(item[key])
        for key in allowed
        if key in item
    }


def serialize_candidate(item):

    allowed = (
        "provider",
        "url",
        "title",
        "hostname",
        "snippet",
        "topic",
        "origin",
        "score",
        "trust_status",
        "official",
        "eligible_for_research",
        "trust_reason",
        "expires_at",
    )

    return {
        key: deepcopy(item[key])
        for key in allowed
        if key in item
    }


# ============================================================
# Node 11 - Generate report
# ============================================================

def report_node(state: ResearchState) -> dict:

    started = time.monotonic()

    try:

        if state.get("workflow_status") != "failed":

            validate_active_evidence(
                state,
                state.get("evidence", []),
            )
            session_id = state.get("session_id")
            if session_id is not None:

                from app.services.research_service import (
                    authenticate_research_session,
                )

                try:

                    authenticate_research_session(
                        session_id,
                        touch=False,
                    )

                except Exception:

                    raise WorkflowAuthorizationError(
                        "Research session expired or was revoked"
                    ) from None

        status = determine_report_status(state)

        successful = status in ("completed", "partial")

        claims = (
            deepcopy(state.get("verified_claims", []))
            if successful else []
        )

        evidence = (
            deepcopy(state.get("evidence", []))
            if successful else []
        )

        unanswered = (
            build_unanswered_questions(state)
            if state.get("workflow_status") != "failed"
            else []
        )

        if status == "completed" and unanswered:

            status = "partial"

        full_guide = (
            state.get("research_mode") == "full_guide"
        )

        # Engineering estimates and difficulty are handled
        # by our existing quality assessment layer.
        # Do not invent durations from setup instructions.

        difficulty = "Unknown"

        setup_estimate = (
            "Unknown" if full_guide
            else "Not requested"
        )

        approval_estimate = (
            "Unknown" if full_guide
            else "Not requested"
        )

        approval_statements = get_supported_statements(
            claims,
            "approval_timeline",
        )

        if full_guide and approval_statements:

            approval_estimate = " ".join(
                approval_statements
            )

        final_status = (
            "awaiting_confirmation"
            if status == "source_confirmation_required"
            else status
        )

        final_state = combine_updates(
            state,
            {
                "evidence": evidence,
                "verified_claims": claims,
                "unanswered_questions": unanswered,
            },
        )

        final_updates = finalize_research_state(
            final_state,
            final_status,
        )

        final_state.update(final_updates)

        trace = trace_update(
            final_state,
            "report",
            "completed",
            f"Research finished with status {status}",
            started,
        )

        final_state.update(trace)

        verification = summarize_verification(claims)

        evidence_summary = summarize_evidence(evidence)

        # Preserve the original IntegrationReport fields.

        report = {
            "provider": state["provider"],
            "question": state["question"],

            "status": status,

            "difficulty": difficulty,
            "setup_estimate": setup_estimate,
            "approval_estimate": approval_estimate,

            "claims": claims,

            "sources": [
                serialize_source(item)
                for item in evidence
            ],

            "unconfirmed_candidates": [
                serialize_candidate(item)
                for item in state.get(
                    "unconfirmed_candidates", []
                )
            ] if not state.get("publication_safe") else [],

            "unanswered_questions": unanswered,

            "errors": as_list(
                final_state.get("errors")
            ),

            "verification_summary": verification,

            # Legacy frontend expects a list of strings.

            "workflow_trace": as_list(
                final_state.get("trace")
            ),

            "generated_at": utc_now_iso(),

            "testing_status": (
                "Documentation research only. "
                "No real OAuth installation or provider "
                "approval tested."
            ),

            # Phase 5B extensions.

            "workflow_version": WORKFLOW_VERSION,

            "research_id": state.get("research_id"),

            "research_mode": state.get("research_mode"),

            "research_purpose": state.get(
                "research_purpose"
            ),

            "visibility": state.get(
                "visibility", "shared"
            ),

            "publication_safe": state.get(
                "publication_safe", False
            ),

            "publication_eligible": (
                final_state.get(
                    "publication_eligible", False
                )
                and successful
            ),

            "publication_blockers": final_state.get(
                "publication_blockers", []
            ),

            "contains_session_evidence": (
                evidence_summary["has_session_evidence"]
            ),

            "evidence_summary": evidence_summary,

            "category_coverage": calculate_category_coverage(
                evidence,
                claims,
                state.get("requested_categories", []),
                (
                    list(REQUIRED_GUIDE_CATEGORIES)
                    if full_guide else []
                ),
            ),

            "source_confirmation_required": (
                status == "source_confirmation_required"
            ),

            "has_unconfirmed_candidates": bool(
                state.get("unconfirmed_candidates")
            ) and not state.get("publication_safe"),

            "source_confirmation": {
                "required": (
                    status == "source_confirmation_required"
                ),

                "pending_count": len(
                    state.get("unconfirmed_candidates", [])
                ) if not state.get("publication_safe") else 0,

                "confirmed_count": len(
                    state.get("confirmed_sources", [])
                ),

                "can_confirm_sources": (
                    can_use_session_sources(state)
                    and not state.get("publication_safe")
                ),
            },

            "recovery_attempts": safe_int(
                state.get("recovery_attempts")
            ),

            "recovery_history": deepcopy(
                state.get("recovery_history", [])
            ),

            "ingestion_diagnostics": deepcopy(
                state.get("ingestion_diagnostics", {})
            ),

            "retrieval_diagnostics": deepcopy(
                state.get("retrieval_diagnostics", {})
            ),

            "structured_errors": deepcopy(
                final_state.get("structured_errors", [])
            ),

            "structured_workflow_trace": deepcopy(
                final_state.get("workflow_trace", [])
            ),

            "diagnostics": get_state_diagnostics(
                final_state
            ),

            "limitations": [
                "User-confirmed documentation is not "
                "independently verified as official.",

                "Claim support rate measures evidence "
                "support, not real-world accuracy.",

                "No live OAuth installation or provider "
                "approval has been performed.",
            ],
        }

        # A final check immediately before returning the
        # report. API delivery must also enforce access.

        if successful:

            validate_active_evidence(
                final_state,
                evidence,
            )

        return {
            **final_updates,
            **trace,

            "evidence": evidence,
            "verified_claims": claims,

            "unanswered_questions": unanswered,

            "report": report,
        }

    except Exception:

        cleared = authorization_failure(
            state,
            "report",
            started,
        )

        report = {
            "provider": state.get("provider", ""),
            "question": state.get("question", ""),

            "status": "failed",

            "difficulty": "Unknown",
            "setup_estimate": "Unknown",
            "approval_estimate": "Unknown",

            "claims": [],
            "sources": [],

            "unconfirmed_candidates": [],
            "unanswered_questions": [],

            "errors": [
                "Research report could not be safely generated"
            ],

            "verification_summary": (
                summarize_verification([])
            ),

            "workflow_trace": cleared.get("trace", []),

            "generated_at": utc_now_iso(),

            "testing_status": (
                "No OAuth installation or provider "
                "approval tested."
            ),

            "publication_eligible": False,
            "contains_session_evidence": False,
            "source_confirmation_required": False,
        }

        return {
            **cleared,
            "report": report,
        }


# ============================================================
# Conditional routing
# ============================================================

def route_after_initialize(state):

    if state.get("workflow_status") == "failed":

        return "report"

    return "authorize"


def route_after_authorize(state):

    if state.get("workflow_status") == "failed":

        return "report"

    return "discover"


def route_after_discover(state):

    if state.get("workflow_status") == "failed":

        return "report"

    if state.get("eligible_sources"):

        return "ingest"

    if state.get("indexed_chunks", 0) > 0:

        return "retrieve"

    if (
        state.get("source_confirmation_required")
        and not state.get("publication_safe")
    ):

        return "confirmation"

    return "report"


def route_after_ingest(state):

    if state.get("workflow_status") == "failed":

        return "report"

    if state.get("indexed_chunks", 0) > 0:

        return "retrieve"

    if (
        state.get("has_unconfirmed_candidates")
        and not state.get("publication_safe")
    ):

        return "confirmation"

    return "report"


def route_after_retrieve(state):

    if state.get("workflow_status") == "failed":

        return "report"

    if state.get("evidence"):

        return "research"

    if (
        state.get("has_unconfirmed_candidates")
        and not state.get("publication_safe")
    ):

        return "confirmation"

    return "report"


def route_after_research(state):

    if state.get("workflow_status") == "failed":

        return "report"

    if state.get("draft", {}).get("claims"):

        return "verify"

    return route_after_verify(state)


def route_after_verify(state):

    if state.get("workflow_status") == "failed":

        return "report"

    if not state.get("evidence"):

        return "report"

    attempts = safe_int(
        state.get("recovery_attempts", 0)
    )

    limit = min(
        safe_int(
            state.get("max_recovery_attempts", 2)
        ),
        MAX_RECOVERY_ATTEMPTS,
    )

    if (
        state.get("research_mode") == "full_guide"
        and get_missing_required_categories(state)
        and attempts < limit
    ):

        return "recovery"

    return "revalidate"


# ============================================================
# Build LangGraph
# ============================================================

def build_research_graph():

    workflow = StateGraph(ResearchState)

    workflow.add_node(
        "initialize", initialize_node
    )

    workflow.add_node(
        "authorize", authorize_node
    )

    workflow.add_node(
        "discover", discover_node
    )

    workflow.add_node(
        "confirmation", confirmation_node
    )

    workflow.add_node(
        "ingest", ingest_node
    )

    workflow.add_node(
        "retrieve", retrieve_node
    )

    workflow.add_node(
        "research", research_node
    )

    workflow.add_node(
        "verify", verify_node
    )

    workflow.add_node(
        "recovery", recovery_node
    )

    workflow.add_node(
        "revalidate", revalidate_node
    )

    workflow.add_node(
        "report", report_node
    )

    workflow.add_edge(
        START,
        "initialize",
    )

    workflow.add_conditional_edges(
        "initialize",
        route_after_initialize,
        {
            "authorize": "authorize",
            "report": "report",
        },
    )

    workflow.add_conditional_edges(
        "authorize",
        route_after_authorize,
        {
            "discover": "discover",
            "report": "report",
        },
    )

    workflow.add_conditional_edges(
        "discover",
        route_after_discover,
        {
            "ingest": "ingest",
            "retrieve": "retrieve",
            "confirmation": "confirmation",
            "report": "report",
        },
    )

    workflow.add_conditional_edges(
        "ingest",
        route_after_ingest,
        {
            "retrieve": "retrieve",
            "confirmation": "confirmation",
            "report": "report",
        },
    )

    workflow.add_conditional_edges(
        "retrieve",
        route_after_retrieve,
        {
            "research": "research",
            "confirmation": "confirmation",
            "report": "report",
        },
    )

    workflow.add_conditional_edges(
        "research",
        route_after_research,
        {
            "verify": "verify",
            "recovery": "recovery",
            "revalidate": "revalidate",
            "report": "report",
        },
    )

    workflow.add_conditional_edges(
        "verify",
        route_after_verify,
        {
            "recovery": "recovery",
            "revalidate": "revalidate",
            "report": "report",
        },
    )

    workflow.add_conditional_edges(
        "recovery",
        route_after_verify,
        {
            "recovery": "recovery",
            "revalidate": "revalidate",
            "report": "report",
        },
    )

    workflow.add_edge(
        "confirmation",
        "report",
    )

    workflow.add_edge(
        "revalidate",
        "report",
    )

    workflow.add_edge(
        "report",
        END,
    )

    # No persistent checkpointer.
    # Private session state must not be persisted
    # in a shared LangGraph checkpoint store.

    return workflow.compile()


# Preserve existing public interface.

research_graph = build_research_graph()


# ============================================================
# Workflow invocation helper
# ============================================================

def invoke_research_workflow(
    state: ResearchState,
) -> dict:

    """
    Preferred internal entry point.

    Returns only the final report rather than the
    complete LangGraph state.
    """

    result = research_graph.invoke(
        state,
        config={
            "recursion_limit": 40,
        },
    )

    report = result.get("report")

    if not isinstance(report, dict):

        raise WorkflowError(
            "Research workflow did not return a report"
        )

    return report


# ============================================================
# Health diagnostics
# ============================================================

def get_workflow_health():

    return {
        "status": "configured",
        "workflow_version": WORKFLOW_VERSION,

        "framework": "LangGraph",

        "nodes": [
            "initialize",
            "authorize",
            "discover",
            "confirmation",
            "ingest",
            "retrieve",
            "research",
            "verify",
            "recovery",
            "revalidate",
            "report",
        ],

        "session_aware": True,
        "session_authentication_external": True,

        "official_evidence_filtering": True,
        "session_approval_revalidation": True,

        "source_confirmation_routing": True,
        "publication_safe_mode": True,

        "category_recovery": True,

        "maximum_recovery_attempts": (
            MAX_RECOVERY_ATTEMPTS
        ),

        "maximum_full_guide_evidence": (
            MAX_FULL_GUIDE_EVIDENCE
        ),

        "maximum_focused_evidence": (
            MAX_FOCUSED_EVIDENCE
        ),

        "minimum_similarity": DEFAULT_MIN_SIMILARITY,

        "persistent_checkpoints": False,

        "additional_dependencies": False,

        "checked_at": utc_now_iso(),
    }


# ============================================================
# Safe CLI diagnostics
# ============================================================

if __name__ == "__main__":

    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(
        description="APM research workflow diagnostics"
    )

    parser.add_argument(
        "--health",
        action="store_true",
    )

    parser.add_argument(
        "--graph",
        action="store_true",
    )

    parser.add_argument(
        "--provider",
        default="slack",
    )

    parser.add_argument(
        "--question",
        default=None,
    )

    parser.add_argument(
        "--run",
        action="store_true",
    )

    parser.add_argument(
        "--publication-safe",
        action="store_true",
    )

    parser.add_argument(
        "--force-refresh",
        action="store_true",
    )

    parser.add_argument(
        "--recovery-attempts",
        type=int,
        choices=range(0, 7),
        default=2,
    )

    args = parser.parse_args()

    try:

        if args.graph:

            print(
                research_graph.get_graph().draw_mermaid()
            )

        elif args.run:

            kwargs = {
                "provider": args.provider,

                "force_refresh": args.force_refresh,

                "publication_safe": args.publication_safe,

                "max_recovery_attempts": (
                    args.recovery_attempts
                ),
            }

            if args.question:

                kwargs["question"] = args.question

            state = create_research_state(**kwargs)

            report = invoke_research_workflow(state)

            print(json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
            ))

        else:

            print(json.dumps(
                get_workflow_health(),
                indent=2,
            ))

    except Exception as exc:

        print(json.dumps({
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": "Workflow operation failed",
        }, indent=2))

        sys.exit(1)
