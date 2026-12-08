
"""
APM Integrations - Session-Aware RAG Retriever.

Phase 5B File 8.

Features:
- Secure vector store integration.
- Session-aware evidence retrieval.
- OAuth-specific relevance ranking.
- Category-based research.
- Source diversity.
- Boilerplate filtering.
- Evidence deduplication.
- Publication-safe retrieval.
- Configurable similarity thresholds.
- Backward compatibility.

No paid embedding or vector database API required.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import time

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from app.rag.embeddings import embed_query

from app.rag.vector_store import (
    similarity_search,
    revalidate_results,
    MAX_TOP_K,
)

from app.rag.domain_registry import (
    normalize_provider_name,
    normalize_source_url,
    validate_session_id,
)


logger = logging.getLogger(__name__)


# ============================================================
# Configuration
# ============================================================

DEFAULT_TOP_K = 6

MAX_RETRIEVAL_TOP_K = 50

DEFAULT_CANDIDATE_MULTIPLIER = 4

MIN_CANDIDATE_COUNT = 20

DEFAULT_MAX_CHUNKS_PER_SOURCE = 2

DEFAULT_MIN_SIMILARITY = -1.0

DEFAULT_MIN_CONTENT_LENGTH = 30

MAX_QUERY_LENGTH = 2000

MAX_BATCH_QUERIES = 12

MAX_BATCH_RESULTS = 50

SEMANTIC_WEIGHT = 0.75

OAUTH_WEIGHT = 0.10

QUERY_WEIGHT = 0.10

CATEGORY_WEIGHT = 0.05

MAX_BOILERPLATE_PENALTY = 0.20

MAX_BOILERPLATE_RATIO = 0.65


# ============================================================
# Exceptions
# ============================================================

class RetrievalError(Exception):
    """Base retrieval exception."""


class InvalidRetrievalRequest(RetrievalError):
    """Invalid retrieval configuration."""


class RetrievalAuthorizationError(RetrievalError):
    """Invalid evidence authorization."""


# ============================================================
# OAuth relevance vocabulary
# ============================================================

OAUTH_TERMS = (
    "oauth",
    "oauth 2.0",
    "authorization code",
    "authorization endpoint",
    "token endpoint",
    "access token",
    "refresh token",
    "client id",
    "client secret",
    "redirect uri",
    "redirect url",
    "callback url",
    "callback uri",
    "scope",
    "scopes",
    "permission",
    "permissions",
    "consent",
    "authorization",
    "authentication",
    "pkce",
    "code challenge",
    "code verifier",
    "state parameter",
    "token exchange",
    "token rotation",
    "token revocation",
    "app registration",
    "app installation",
    "app approval",
    "app review",
    "developer console",
    "developer portal",
    "developer account",
    "workspace administrator",
    "admin approval",
    "marketplace",
    "api key",
    "service account",
    "webhook",
    "grant type",
)


HIGH_VALUE_OAUTH_TERMS = (
    "authorization code",
    "access token",
    "refresh token",
    "client secret",
    "redirect uri",
    "redirect url",
    "token endpoint",
    "authorization endpoint",
    "pkce",
    "app registration",
    "app review",
    "admin approval",
    "required scopes",
    "token rotation",
)


# ============================================================
# Research category queries
# ============================================================

CATEGORY_QUERIES = {

    "app_registration": (
        "How to register and create a developer "
        "application, obtain client ID and client secret, "
        "and configure application settings"
    ),

    "oauth_flow": (
        "OAuth authorization code flow, authorization "
        "endpoint, token endpoint, access token exchange "
        "and refresh token process"
    ),

    "redirect_uri": (
        "OAuth redirect URI callback URL configuration, "
        "HTTPS requirements, redirect matching and "
        "registered callback restrictions"
    ),

    "permissions": (
        "OAuth permission scopes, required API permissions, "
        "scope configuration, least privilege and "
        "user consent requirements"
    ),

    "approval": (
        "Application approval requirements, workspace "
        "administrator consent, organization approval, "
        "provider verification and marketplace review"
    ),

    "security": (
        "OAuth security requirements, state parameter, "
        "PKCE, client secret protection, token rotation, "
        "token expiration and token revocation"
    ),

    "agent_capabilities": (
        "API operations available to applications and "
        "AI agents using authorized access tokens, "
        "permissions and application credentials"
    ),

    "human_intervention": (
        "Human actions required for application creation, "
        "user consent, administrator authorization, "
        "manual approval and identity verification"
    ),

    "limitations": (
        "OAuth application restrictions, unsupported "
        "operations, API rate limits, permission "
        "limitations and account restrictions"
    ),

    "setup_effort": (
        "OAuth integration setup prerequisites, developer "
        "configuration steps, implementation requirements "
        "and documented setup duration"
    ),

    "approval_timeline": (
        "Documented application review processing time, "
        "provider approval duration, verification waiting "
        "period and marketplace review timeline"
    ),
}


# ============================================================
# Category-specific vocabulary
# ============================================================

CATEGORY_TERMS = {

    "app_registration": (
        "create an app",
        "create an application",
        "register an application",
        "register your app",
        "app registration",
        "developer console",
        "developer portal",
        "developer account",
        "app dashboard",
        "application settings",
        "client id",
        "client secret",
        "app credentials",
    ),

    "oauth_flow": (
        "authorization code",
        "authorization endpoint",
        "token endpoint",
        "access token",
        "refresh token",
        "grant type",
        "token exchange",
        "response_type",
        "grant_type",
        "authorize",
        "oauth",
    ),

    "redirect_uri": (
        "redirect uri",
        "redirect_uri",
        "redirect url",
        "redirect urls",
        "callback url",
        "callback uri",
        "https",
        "exact match",
        "redirect mismatch",
        "registered redirect",
    ),

    "permissions": (
        "scope",
        "scopes",
        "user_scope",
        "permission",
        "permissions",
        "required permissions",
        "bot scopes",
        "user scopes",
        "least privilege",
        "read access",
        "write access",
        "access level",
    ),

    "approval": (
        "app approval",
        "app review",
        "admin approval",
        "administrator approval",
        "administrator consent",
        "admin consent",
        "workspace approval",
        "organization approval",
        "verification",
        "marketplace review",
        "submit for review",
        "approval required",
    ),

    "security": (
        "pkce",
        "state parameter",
        "code verifier",
        "code challenge",
        "client secret",
        "token rotation",
        "token revocation",
        "token expiration",
        "secure storage",
        "csrf",
        "https",
        "security",
    ),

    "agent_capabilities": (
        "api endpoint",
        "api request",
        "api methods",
        "access token",
        "bot token",
        "user token",
        "read",
        "write",
        "create",
        "update",
        "delete",
        "webhook",
        "permissions",
    ),

    "human_intervention": (
        "user consent",
        "admin consent",
        "administrator",
        "sign in",
        "log in",
        "approve",
        "authorize the app",
        "manual approval",
        "identity verification",
        "application review",
        "developer account",
    ),

    "limitations": (
        "restriction",
        "restrictions",
        "limitations",
        "not supported",
        "cannot",
        "rate limit",
        "quota",
        "maximum",
        "restricted scope",
        "account type",
        "access denied",
    ),

    "setup_effort": (
        "prerequisites",
        "requirements",
        "getting started",
        "configuration",
        "setup",
        "implementation",
        "create an app",
        "register",
        "configure",
        "install",
        "integration",
    ),

    "approval_timeline": (
        "review time",
        "review process",
        "processing time",
        "business days",
        "approval process",
        "approval time",
        "verification process",
        "waiting period",
        "review duration",
        "within",
        "weeks",
        "days",
    ),
}


# ============================================================
# Boilerplate vocabulary
# ============================================================

BOILERPLATE_TERMS = (
    "skip to main content",
    "skip to content",
    "table of contents",
    "all rights reserved",
    "privacy policy",
    "terms of service",
    "cookie policy",
    "cookie preferences",
    "accept all cookies",
    "reject all cookies",
    "manage cookies",
    "was this page helpful",
    "was this article helpful",
    "give us feedback",
    "edit this page",
    "previous page",
    "next page",
    "back to top",
    "subscribe to our newsletter",
    "follow us on",
    "contact support",
    "copyright",
    "navigation menu",
    "search documentation",
    "toggle navigation",
    "open menu",
    "close menu",
)


STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were",
    "to", "of", "for", "in", "on", "at", "by",
    "and", "or", "with", "from", "that", "this",
    "it", "as", "be", "can", "could", "would",
    "should", "how", "what", "when", "where",
    "which", "why", "does", "do", "did",
    "me", "my", "we", "our", "you", "your",
    "please", "tell", "explain", "about",
    "generate", "complete", "including",
}


# ============================================================
# General utilities
# ============================================================

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_text(text: str) -> str:

    if not isinstance(text, str):
        return ""

    text = text.casefold()

    return " ".join(text.split())


def content_fingerprint(content: str) -> str:

    normalized = " ".join(content.split())

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


def clamp(value: float, minimum=0.0, maximum=1.0):

    return max(minimum, min(maximum, value))


def validate_query(query: str) -> str:

    if not isinstance(query, str):
        raise InvalidRetrievalRequest(
            "Query must be a string"
        )

    query = query.strip()

    if not query:
        raise InvalidRetrievalRequest(
            "Query cannot be empty"
        )

    if len(query) > MAX_QUERY_LENGTH:
        raise InvalidRetrievalRequest(
            f"Query exceeds {MAX_QUERY_LENGTH} characters"
        )

    return query


def normalize_category(
    category: str | None,
) -> str | None:

    if category is None:
        return None

    if not isinstance(category, str):
        raise InvalidRetrievalRequest(
            "Category must be a string"
        )

    category = category.strip().lower()

    category = re.sub(
        r"[\s-]+",
        "_",
        category,
    )

    if category not in CATEGORY_QUERIES:
        raise InvalidRetrievalRequest(
            f"Unsupported research category: {category}"
        )

    return category


def validate_retrieval_parameters(
    top_k: int,
    min_similarity: float,
    max_chunks_per_source: int,
    candidate_multiplier: int,
    min_content_length: int,
):

    if (
        isinstance(top_k, bool)
        or not isinstance(top_k, int)
        or not 1 <= top_k <= MAX_RETRIEVAL_TOP_K
    ):
        raise InvalidRetrievalRequest(
            f"top_k must be between 1 and "
            f"{MAX_RETRIEVAL_TOP_K}"
        )

    if (
        isinstance(min_similarity, bool)
        or not isinstance(min_similarity, (int, float))
        or not math.isfinite(min_similarity)
        or not -1 <= min_similarity <= 1
    ):
        raise InvalidRetrievalRequest(
            "min_similarity must be between -1 and 1"
        )

    if (
        isinstance(max_chunks_per_source, bool)
        or not isinstance(max_chunks_per_source, int)
        or not 1 <= max_chunks_per_source <= 50
    ):
        raise InvalidRetrievalRequest(
            "max_chunks_per_source must be between 1 and 50"
        )

    if (
        isinstance(candidate_multiplier, bool)
        or not isinstance(candidate_multiplier, int)
        or not 1 <= candidate_multiplier <= 10
    ):
        raise InvalidRetrievalRequest(
            "candidate_multiplier must be between 1 and 10"
        )

    if (
        isinstance(min_content_length, bool)
        or not isinstance(min_content_length, int)
        or not 1 <= min_content_length <= 10000
    ):
        raise InvalidRetrievalRequest(
            "Invalid minimum content length"
        )


# ============================================================
# Keyword matching
# ============================================================

def contains_term(
    normalized_text: str,
    term: str,
) -> bool:

    term = normalize_text(term)

    if not term:
        return False

    pattern = (
        r"(?<!\w)"
        + re.escape(term)
        + r"(?!\w)"
    )

    return bool(
        re.search(pattern, normalized_text)
    )


def find_matching_terms(
    text: str,
    terms,
) -> list[str]:

    normalized = normalize_text(text)

    return [
        term
        for term in terms
        if contains_term(normalized, term)
    ]


def tokenize_query(query: str) -> set[str]:

    tokens = re.findall(
        r"[a-zA-Z0-9_]+",
        query.lower(),
    )

    return {
        token
        for token in tokens
        if (
            len(token) >= 3
            and token not in STOP_WORDS
        )
    }


# ============================================================
# OAuth relevance scoring
# ============================================================

def calculate_oauth_relevance(
    content: str,
) -> float:

    standard_matches = find_matching_terms(
        content,
        OAUTH_TERMS,
    )

    important_matches = find_matching_terms(
        content,
        HIGH_VALUE_OAUTH_TERMS,
    )

    standard_score = min(
        len(standard_matches) / 8,
        1.0,
    )

    important_score = min(
        len(important_matches) / 4,
        1.0,
    )

    return clamp(
        0.6 * standard_score
        + 0.4 * important_score
    )


def calculate_query_relevance(
    content: str,
    query: str,
) -> float:

    query_tokens = tokenize_query(query)

    if not query_tokens:
        return 0.0

    content_tokens = tokenize_query(content)

    matched = query_tokens.intersection(
        content_tokens
    )

    return len(matched) / len(query_tokens)


def calculate_category_relevance(
    content: str,
    category: str | None,
) -> float:

    if category is None:
        return 0.0

    category = normalize_category(category)

    terms = CATEGORY_TERMS[category]

    matches = find_matching_terms(
        content,
        terms,
    )

    score = min(
        len(matches) / 4,
        1.0,
    )

    # Token expiration is not an approval timeline.
    # Penalize ambiguous duration-only evidence.

    if category == "approval_timeline":

        normalized = normalize_text(content)

        lifecycle_terms = (
            "token expires",
            "token expiration",
            "access token lifetime",
            "authorization code expires",
            "refresh token expires",
            "token rotation",
        )

        approval_terms = (
            "app review",
            "application review",
            "approval process",
            "review process",
            "verification process",
            "marketplace review",
        )

        lifecycle_match = any(
            contains_term(normalized, term)
            for term in lifecycle_terms
        )

        approval_match = any(
            contains_term(normalized, term)
            for term in approval_terms
        )

        if lifecycle_match and not approval_match:
            score *= 0.20

    return clamp(score)


# ============================================================
# Boilerplate detection
# ============================================================

def calculate_boilerplate_ratio(
    content: str,
) -> float:

    normalized = normalize_text(content)

    if not normalized:
        return 1.0

    intervals = []

    for phrase in BOILERPLATE_TERMS:

        pattern = (
            r"(?<!\w)"
            + re.escape(phrase)
            + r"(?!\w)"
        )

        for match in re.finditer(
            pattern,
            normalized,
        ):
            intervals.append(
                (match.start(), match.end())
            )

    if not intervals:
        return 0.0

    intervals.sort()

    merged = []

    for start, end in intervals:

        if merged and start <= merged[-1][1]:

            merged[-1] = (
                merged[-1][0],
                max(merged[-1][1], end),
            )

        else:
            merged.append((start, end))

    matched_characters = sum(
        end - start
        for start, end in merged
    )

    return clamp(
        matched_characters / len(normalized)
    )


def calculate_boilerplate_penalty(
    content: str,
) -> float:

    ratio = calculate_boilerplate_ratio(
        content
    )

    return min(
        ratio * 0.5,
        MAX_BOILERPLATE_PENALTY,
    )


def is_boilerplate_chunk(
    content: str,
) -> bool:

    ratio = calculate_boilerplate_ratio(
        content
    )

    return ratio >= MAX_BOILERPLATE_RATIO


# ============================================================
# Evidence validation
# ============================================================

def get_chunk_identity(
    candidate: dict,
) -> str:

    chunk_id = candidate.get("chunk_id")

    if chunk_id:
        return str(chunk_id)

    identifier = candidate.get("id")

    scope = candidate.get(
        "storage_scope",
        "shared",
    )

    if identifier is not None:

        identifier = str(identifier)

        if identifier.startswith(
            ("shared:", "session:")
        ):
            return identifier

        return f"{scope}:{identifier}"

    return (
        str(candidate.get("source_url", ""))
        + ":"
        + content_fingerprint(
            candidate.get("content", "")
        )
    )


def valid_similarity_score(value) -> bool:

    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and -1.0 <= value <= 1.0
    )


def is_publication_safe(
    candidate: dict,
) -> bool:

    return (
        candidate.get("storage_scope") == "shared"
        and candidate.get("trust_status") == "official"
        and candidate.get("official") is True
        and candidate.get("publication_eligible") is True
    )


def is_valid_candidate(
    candidate: dict,
    *,
    provider: str,
    session_id: str | None = None,
    publication_safe: bool = False,
    min_content_length: int = DEFAULT_MIN_CONTENT_LENGTH,
) -> bool:

    if not isinstance(candidate, dict):
        return False

    if candidate.get("provider") != provider:
        return False

    content = candidate.get("content")

    if (
        not isinstance(content, str)
        or len(content.strip()) < min_content_length
        or "\x00" in content
    ):
        return False

    if not valid_similarity_score(
        candidate.get("score")
    ):
        return False

    try:

        normalize_source_url(
            candidate.get("source_url", "")
        )

    except Exception:
        return False

    scope = candidate.get("storage_scope")

    trust = candidate.get("trust_status")

    if scope == "shared":

        if (
            trust != "official"
            or candidate.get("official") is not True
        ):
            return False

    elif scope == "session":

        if session_id is None:
            return False

        if (
            trust != "user_confirmed"
            or candidate.get("official") is not False
            or candidate.get("publication_eligible") is not False
        ):
            return False

    else:
        return False

    if publication_safe:

        if not is_publication_safe(candidate):
            return False

    return True


# ============================================================
# Hybrid relevance ranking
# ============================================================

def calculate_relevance_score(
    candidate: dict,
    query: str,
    category: str | None = None,
) -> dict:

    content = candidate["content"]

    semantic_score = float(
        candidate["score"]
    )

    # Convert cosine similarity from [-1, 1]
    # to [0, 1] for hybrid ranking only.

    normalized_semantic = clamp(
        (semantic_score + 1.0) / 2.0
    )

    oauth_score = calculate_oauth_relevance(
        content
    )

    query_score = calculate_query_relevance(
        content,
        query,
    )

    category_score = calculate_category_relevance(
        content,
        category,
    )

    boilerplate_penalty = (
        calculate_boilerplate_penalty(content)
    )

    # Redistribute category weight to semantic
    # relevance when no category is requested.

    semantic_weight = SEMANTIC_WEIGHT

    category_weight = CATEGORY_WEIGHT

    if category is None:

        semantic_weight += category_weight

        category_weight = 0.0

    ranking_score = (
        semantic_weight * normalized_semantic
        + OAUTH_WEIGHT * oauth_score
        + QUERY_WEIGHT * query_score
        + category_weight * category_score
        - boilerplate_penalty
    )

    return {
        "semantic_similarity": semantic_score,
        "oauth_relevance": round(oauth_score, 4),
        "query_relevance": round(query_score, 4),
        "category_relevance": round(category_score, 4),
        "boilerplate_penalty": round(
            boilerplate_penalty,
            4,
        ),
        "ranking_score": round(
            clamp(ranking_score),
            6,
        ),
    }


def rank_candidate(
    candidate: dict,
    query: str,
    category: str | None = None,
) -> dict:

    result = dict(candidate)

    scores = calculate_relevance_score(
        candidate,
        query,
        category,
    )

    result.update(scores)

    result["retrieval_category"] = category

    result["matched_oauth_terms"] = (
        find_matching_terms(
            candidate["content"],
            OAUTH_TERMS,
        )
    )

    result["matched_category_terms"] = (
        find_matching_terms(
            candidate["content"],
            CATEGORY_TERMS[category],
        )
        if category is not None
        else []
    )

    # Preserve the original cosine score.
    # ranking_score is a separate heuristic.

    result["score"] = candidate["score"]

    result["similarity_score"] = candidate["score"]

    return result


def ranking_key(candidate: dict) -> tuple:

    return (
        -float(candidate.get("ranking_score", 0.0)),
        -float(candidate.get("score", -1.0)),
        0 if candidate.get("official") else 1,
        candidate.get("source_url", ""),
        str(candidate.get("chunk_id", "")),
    )


# ============================================================
# Evidence deduplication
# ============================================================

def deduplicate_candidates(
    candidates: list[dict],
    *,
    exclude_ids=None,
) -> list[dict]:

    excluded = {
        str(identifier)
        for identifier in (exclude_ids or [])
    }

    seen_ids = set()

    seen_content = set()

    unique = []

    for candidate in sorted(
        candidates,
        key=ranking_key,
    ):

        identity = get_chunk_identity(
            candidate
        )

        raw_id = str(
            candidate.get("id", "")
        )

        if identity in excluded or raw_id in excluded:
            continue

        if identity in seen_ids:
            continue

        try:

            source_url = normalize_source_url(
                candidate["source_url"]
            )

        except Exception:
            continue

        fingerprint = content_fingerprint(
            candidate["content"]
        )

        content_identity = (
            source_url,
            fingerprint,
        )

        if content_identity in seen_content:
            continue

        seen_ids.add(identity)

        seen_content.add(content_identity)

        unique.append(candidate)

    return unique


# ============================================================
# Source diversity
# ============================================================

def select_diverse_evidence(
    candidates: list[dict],
    top_k: int,
    *,
    max_chunks_per_source: int = (
        DEFAULT_MAX_CHUNKS_PER_SOURCE
    ),
    allow_source_fallback: bool = True,
) -> list[dict]:

    ranked = sorted(
        candidates,
        key=ranking_key,
    )

    selected = []

    deferred = []

    source_counts = Counter()

    for candidate in ranked:

        try:

            source_url = normalize_source_url(
                candidate["source_url"]
            )

        except Exception:
            continue

        if (
            source_counts[source_url]
            >= max_chunks_per_source
        ):

            deferred.append(candidate)

            continue

        selected.append(candidate)

        source_counts[source_url] += 1

        if len(selected) >= top_k:
            break

    # If there are too few distinct sources,
    # fill remaining slots with relevant evidence
    # from already selected sources.

    if (
        allow_source_fallback
        and len(selected) < top_k
    ):

        remaining = top_k - len(selected)

        selected.extend(
            deferred[:remaining]
        )

    return sorted(
        selected,
        key=ranking_key,
    )


# ============================================================
# Final authorization validation
# ============================================================

def revalidate_ranked_candidates(
    candidates: list[dict],
    provider: str,
    session_id: str | None,
    *,
    publication_safe: bool = False,
) -> list[dict]:

    if not candidates:
        return []

    # Reuse File 7 authorization instead of
    # implementing another approval system.

    validated = revalidate_results(
        candidates,
        provider,
        session_id,
        len(candidates),
    )

    if publication_safe:

        validated = [
            candidate
            for candidate in validated
            if is_publication_safe(candidate)
        ]

    return validated


# ============================================================
# Main retrieval interface
# ============================================================

def retrieve_documents(
    provider: str,
    query: str,
    top_k: int = DEFAULT_TOP_K,
    *,
    session_id: str | None = None,
    category: str | None = None,
    publication_safe: bool = False,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    max_chunks_per_source: int = (
        DEFAULT_MAX_CHUNKS_PER_SOURCE
    ),
    candidate_multiplier: int = (
        DEFAULT_CANDIDATE_MULTIPLIER
    ),
    min_content_length: int = (
        DEFAULT_MIN_CONTENT_LENGTH
    ),
    exclude_ids=None,
    include_shared: bool = True,
    include_session: bool = True,
    allow_source_fallback: bool = True,
    filter_boilerplate: bool = True,
) -> list[dict]:

    """
    Backward-compatible RAG retrieval.

    Existing usage:

        retrieve_documents(
            "slack",
            "How does OAuth work?",
            top_k=6,
        )

    Session-aware usage:

        retrieve_documents(
            "customapp",
            "OAuth setup",
            session_id=session_id,
        )

    Publication-safe usage:

        retrieve_documents(
            "slack",
            "OAuth setup",
            publication_safe=True,
        )
    """

    result = retrieve_with_diagnostics(
        provider=provider,
        query=query,
        top_k=top_k,
        session_id=session_id,
        category=category,
        publication_safe=publication_safe,
        min_similarity=min_similarity,
        max_chunks_per_source=max_chunks_per_source,
        candidate_multiplier=candidate_multiplier,
        min_content_length=min_content_length,
        exclude_ids=exclude_ids,
        include_shared=include_shared,
        include_session=include_session,
        allow_source_fallback=allow_source_fallback,
        filter_boilerplate=filter_boilerplate,
    )

    return result["results"]


def retrieve_with_diagnostics(
    provider: str,
    query: str,
    top_k: int = DEFAULT_TOP_K,
    *,
    session_id: str | None = None,
    category: str | None = None,
    publication_safe: bool = False,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    max_chunks_per_source: int = (
        DEFAULT_MAX_CHUNKS_PER_SOURCE
    ),
    candidate_multiplier: int = (
        DEFAULT_CANDIDATE_MULTIPLIER
    ),
    min_content_length: int = (
        DEFAULT_MIN_CONTENT_LENGTH
    ),
    exclude_ids=None,
    include_shared: bool = True,
    include_session: bool = True,
    allow_source_fallback: bool = True,
    filter_boilerplate: bool = True,
) -> dict:

    started_at = time.monotonic()

    provider = normalize_provider_name(
        provider
    )

    query = validate_query(query)

    category = normalize_category(category)

    validate_retrieval_parameters(
        top_k,
        min_similarity,
        max_chunks_per_source,
        candidate_multiplier,
        min_content_length,
    )

    if session_id is not None:

        validate_session_id(
            session_id
        )

    flags = (
        publication_safe,
        include_shared,
        include_session,
        allow_source_fallback,
        filter_boilerplate,
    )

    if not all(
        isinstance(flag, bool)
        for flag in flags
    ):
        raise InvalidRetrievalRequest(
            "Retrieval flags must be boolean"
        )

    # Publication mode never queries private
    # session document storage.

    if publication_safe:

        if not include_shared:
            raise InvalidRetrievalRequest(
                "Publication-safe retrieval requires "
                "shared evidence"
            )

        include_session = False

    if (
        not include_shared
        and include_session
        and session_id is None
    ):
        raise RetrievalAuthorizationError(
            "Private retrieval requires a session"
        )

    if not include_shared and not include_session:

        raise InvalidRetrievalRequest(
            "At least one storage scope is required"
        )

    candidate_count = min(
        MAX_TOP_K,
        max(
            top_k * candidate_multiplier,
            MIN_CANDIDATE_COUNT,
        ),
    )

    diagnostics = {
        "provider": provider,
        "category": category,
        "requested_top_k": top_k,
        "candidate_count": candidate_count,
        "publication_safe": publication_safe,
        "session_enabled": (
            session_id is not None
            and include_session
        ),
        "minimum_similarity": min_similarity,
        "vector_candidates": 0,
        "invalid_candidates": 0,
        "boilerplate_filtered": 0,
        "ranked_candidates": 0,
        "duplicates_or_excluded": 0,
        "authorization_filtered": 0,
        "returned_chunks": 0,
        "shared_results": 0,
        "session_results": 0,
        "unique_sources": 0,
    }

    # --------------------------------------------------------
    # Step 1: Local query embedding.
    # --------------------------------------------------------

    query_embedding = embed_query(query)

    # --------------------------------------------------------
    # Step 2: Authorized vector search.
    # --------------------------------------------------------

    raw_candidates = similarity_search(
        query_embedding=query_embedding,
        provider=provider,
        top_k=candidate_count,
        session_id=session_id,
        include_shared=include_shared,
        include_session=include_session,
        min_score=min_similarity,
    )

    diagnostics["vector_candidates"] = len(
        raw_candidates
    )

    ranked = []

    # --------------------------------------------------------
    # Step 3: Evidence validation and relevance ranking.
    # --------------------------------------------------------

    for candidate in raw_candidates:

        if not is_valid_candidate(
            candidate,
            provider=provider,
            session_id=session_id,
            publication_safe=publication_safe,
            min_content_length=min_content_length,
        ):

            diagnostics["invalid_candidates"] += 1

            continue

        if (
            candidate.get("storage_scope") == "session"
            and not include_session
        ):

            diagnostics["invalid_candidates"] += 1

            continue

        if (
            candidate.get("storage_scope") == "shared"
            and not include_shared
        ):

            diagnostics["invalid_candidates"] += 1

            continue

        if (
            filter_boilerplate
            and is_boilerplate_chunk(
                candidate["content"]
            )
        ):

            diagnostics["boilerplate_filtered"] += 1

            continue

        ranked.append(
            rank_candidate(
                candidate,
                query,
                category,
            )
        )

    diagnostics["ranked_candidates"] = len(
        ranked
    )

    # --------------------------------------------------------
    # Step 4: Remove duplicate evidence.
    # --------------------------------------------------------

    unique = deduplicate_candidates(
        ranked,
        exclude_ids=exclude_ids,
    )

    diagnostics["duplicates_or_excluded"] = (
        len(ranked) - len(unique)
    )

    # --------------------------------------------------------
    # Step 5: Revalidate candidates before final selection.
    # --------------------------------------------------------

    authorized = revalidate_ranked_candidates(
        unique,
        provider,
        session_id,
        publication_safe=publication_safe,
    )

    diagnostics["authorization_filtered"] = (
        len(unique) - len(authorized)
    )

    # --------------------------------------------------------
    # Step 6: Select diverse evidence.
    # --------------------------------------------------------

    selected = select_diverse_evidence(
        authorized,
        top_k,
        max_chunks_per_source=max_chunks_per_source,
        allow_source_fallback=allow_source_fallback,
    )

    # --------------------------------------------------------
    # Step 7: Final authorization check.
    # --------------------------------------------------------

    results = revalidate_ranked_candidates(
        selected,
        provider,
        session_id,
        publication_safe=publication_safe,
    )

    diagnostics["authorization_filtered"] += (
        len(selected) - len(results)
    )

    diagnostics["returned_chunks"] = len(results)

    diagnostics["shared_results"] = sum(
        result["storage_scope"] == "shared"
        for result in results
    )

    diagnostics["session_results"] = sum(
        result["storage_scope"] == "session"
        for result in results
    )

    diagnostics["unique_sources"] = len({
        normalize_source_url(result["source_url"])
        for result in results
    })

    diagnostics["duration_seconds"] = round(
        time.monotonic() - started_at,
        3,
    )

    logger.info(
        "Retrieval provider=%s category=%s "
        "candidates=%s returned=%s shared=%s session=%s",
        provider,
        category,
        diagnostics["vector_candidates"],
        diagnostics["returned_chunks"],
        diagnostics["shared_results"],
        diagnostics["session_results"],
    )

    return {
        "provider": provider,
        "category": category,
        "results": results,
        "diagnostics": diagnostics,
        "retrieved_at": utc_now_iso(),
    }


# ============================================================
# Category-based retrieval
# ============================================================

def get_category_query(
    category: str,
    provider: str | None = None,
) -> str:

    category = normalize_category(category)

    if category is None:
        raise InvalidRetrievalRequest(
            "Research category is required"
        )

    query = CATEGORY_QUERIES[category]

    if provider is not None:

        provider = normalize_provider_name(
            provider
        )

        query = f"{provider}: {query}"

    return query


def retrieve_category(
    provider: str,
    category: str,
    top_k: int = 4,
    exclude_ids=None,
    *,
    session_id: str | None = None,
    publication_safe: bool = False,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    max_chunks_per_source: int = (
        DEFAULT_MAX_CHUNKS_PER_SOURCE
    ),
    query: str | None = None,
) -> list[dict]:

    """
    Compatible category retrieval interface.

    Can replace the older category_retrieval
    implementation once its imports are updated.
    """

    provider = normalize_provider_name(
        provider
    )

    category = normalize_category(category)

    if category is None:
        raise InvalidRetrievalRequest(
            "Research category is required"
        )

    if query is None:

        query = get_category_query(
            category,
            provider,
        )

    return retrieve_documents(
        provider=provider,
        query=query,
        top_k=top_k,
        session_id=session_id,
        category=category,
        publication_safe=publication_safe,
        min_similarity=min_similarity,
        max_chunks_per_source=max_chunks_per_source,
        exclude_ids=exclude_ids,
    )


# ============================================================
# Batch retrieval
# ============================================================

def retrieve_multiple_queries(
    provider: str,
    queries: list[str],
    top_k_per_query: int = 3,
    max_results: int = 16,
    *,
    session_id: str | None = None,
    publication_safe: bool = False,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    max_chunks_per_source: int = 3,
) -> list[dict]:

    provider = normalize_provider_name(
        provider
    )

    if not isinstance(queries, list):

        raise InvalidRetrievalRequest(
            "Queries must be a list"
        )

    if not 1 <= len(queries) <= MAX_BATCH_QUERIES:

        raise InvalidRetrievalRequest(
            f"Provide between 1 and "
            f"{MAX_BATCH_QUERIES} queries"
        )

    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= MAX_BATCH_RESULTS
    ):

        raise InvalidRetrievalRequest(
            "Invalid maximum batch result count"
        )

    validate_retrieval_parameters(
        top_k_per_query,
        min_similarity,
        max_chunks_per_source,
        DEFAULT_CANDIDATE_MULTIPLIER,
        DEFAULT_MIN_CONTENT_LENGTH,
    )

    unique_queries = list(
        dict.fromkeys(
            validate_query(query)
            for query in queries
        )
    )

    collected = []

    for query in unique_queries:

        results = retrieve_documents(
            provider=provider,
            query=query,
            top_k=top_k_per_query,
            session_id=session_id,
            publication_safe=publication_safe,
            min_similarity=min_similarity,
            max_chunks_per_source=max_chunks_per_source,
        )

        collected.extend(results)

    unique = deduplicate_candidates(
        collected
    )

    authorized = revalidate_ranked_candidates(
        unique,
        provider,
        session_id,
        publication_safe=publication_safe,
    )

    selected = select_diverse_evidence(
        authorized,
        max_results,
        max_chunks_per_source=max_chunks_per_source,
    )

    return revalidate_ranked_candidates(
        selected,
        provider,
        session_id,
        publication_safe=publication_safe,
    )


# ============================================================
# Multi-category research
# ============================================================

def retrieve_research_categories(
    provider: str,
    categories: list[str] | None = None,
    *,
    session_id: str | None = None,
    publication_safe: bool = False,
    top_k_per_category: int = 2,
    max_results: int = 16,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    max_chunks_per_source: int = 3,
) -> dict:

    """
    Retrieve evidence across multiple research
    categories while preserving category coverage.
    """

    provider = normalize_provider_name(
        provider
    )

    if categories is None:

        categories = list(
            CATEGORY_QUERIES.keys()
        )

    if (
        not isinstance(categories, list)
        or not 1 <= len(categories) <= len(CATEGORY_QUERIES)
    ):

        raise InvalidRetrievalRequest(
            "Invalid research category list"
        )

    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= MAX_BATCH_RESULTS
    ):

        raise InvalidRetrievalRequest(
            "Invalid maximum result count"
        )

    validate_retrieval_parameters(
        top_k_per_category,
        min_similarity,
        max_chunks_per_source,
        DEFAULT_CANDIDATE_MULTIPLIER,
        DEFAULT_MIN_CONTENT_LENGTH,
    )

    normalized_categories = []

    for category in categories:

        category = normalize_category(category)

        if category is None:
            raise InvalidRetrievalRequest(
                "Research category cannot be empty"
            )

        if category not in normalized_categories:

            normalized_categories.append(category)

    category_results = {}

    collected = []

    for category in normalized_categories:

        results = retrieve_category(
            provider=provider,
            category=category,
            top_k=top_k_per_category,
            session_id=session_id,
            publication_safe=publication_safe,
            min_similarity=min_similarity,
            max_chunks_per_source=max_chunks_per_source,
        )

        category_results[category] = results

        collected.extend(results)

    # Associate every chunk with all categories
    # for which it was retrieved.

    chunk_categories = {}

    for category, results in category_results.items():

        for result in results:

            identity = get_chunk_identity(result)

            chunk_categories.setdefault(
                identity,
                set(),
            ).add(category)

    unique = deduplicate_candidates(collected)

    authorized = revalidate_ranked_candidates(
        unique,
        provider,
        session_id,
        publication_safe=publication_safe,
    )

    authorized_by_id = {
        get_chunk_identity(result): result
        for result in authorized
    }

    selected = []

    selected_ids = set()

    source_counts = Counter()

    # First pass: select one candidate per
    # category when possible.

    for category in normalized_categories:

        if len(selected) >= max_results:
            break

        for result in category_results[category]:

            identity = get_chunk_identity(result)

            if identity not in authorized_by_id:
                continue

            if identity in selected_ids:
                break

            candidate = authorized_by_id[identity]

            url = normalize_source_url(
                candidate["source_url"]
            )

            if (
                source_counts[url]
                >= max_chunks_per_source
            ):
                continue

            selected.append(candidate)

            selected_ids.add(identity)

            source_counts[url] += 1

            break

    # Second pass: fill remaining capacity
    # with the highest-ranked evidence.

    for candidate in sorted(
        authorized,
        key=ranking_key,
    ):

        if len(selected) >= max_results:
            break

        identity = get_chunk_identity(candidate)

        if identity in selected_ids:
            continue

        url = normalize_source_url(
            candidate["source_url"]
        )

        if (
            source_counts[url]
            >= max_chunks_per_source
        ):
            continue

        selected.append(candidate)

        selected_ids.add(identity)

        source_counts[url] += 1

    # Final fallback when only a few source
    # documents exist.

    if len(selected) < max_results:

        for candidate in sorted(
            authorized,
            key=ranking_key,
        ):

            if len(selected) >= max_results:
                break

            identity = get_chunk_identity(candidate)

            if identity in selected_ids:
                continue

            selected.append(candidate)

            selected_ids.add(identity)

    results = revalidate_ranked_candidates(
        selected,
        provider,
        session_id,
        publication_safe=publication_safe,
    )

    coverage = {
        category: 0
        for category in normalized_categories
    }

    for result in results:

        identity = get_chunk_identity(result)

        matched_categories = sorted(
            chunk_categories.get(
                identity,
                set(),
            )
        )

        result["retrieval_categories"] = (
            matched_categories
        )

        for category in matched_categories:

            coverage[category] += 1

    missing_categories = [
        category
        for category, count in coverage.items()
        if count == 0
    ]

    return {
        "provider": provider,
        "results": results,
        "requested_categories": normalized_categories,
        "category_coverage": coverage,
        "missing_categories": missing_categories,
        "total_results": len(results),
        "publication_safe": publication_safe,
        "coverage_type": "retrieval_only",
        "retrieved_at": utc_now_iso(),
    }


# ============================================================
# Publication-safe retrieval
# ============================================================

def retrieve_publication_evidence(
    provider: str,
    query: str,
    top_k: int = DEFAULT_TOP_K,
    *,
    category: str | None = None,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
) -> list[dict]:

    """
    Retrieve evidence eligible for prebuilt
    public guide generation.

    Never reads session-scoped documents.
    """

    return retrieve_documents(
        provider=provider,
        query=query,
        top_k=top_k,
        category=category,
        publication_safe=True,
        include_shared=True,
        include_session=False,
        min_similarity=min_similarity,
    )


# ============================================================
# Research evidence preparation
# ============================================================

def prepare_research_evidence(
    candidates: list[dict],
    *,
    provider: str,
    session_id: str | None = None,
    publication_safe: bool = False,
    max_results: int = 16,
) -> list[dict]:

    """
    Assign stable source IDs for one research run.

    Original source content is preserved so
    the verification agent can validate quotes.
    """

    provider = normalize_provider_name(
        provider
    )

    if session_id is not None:

        validate_session_id(session_id)

    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= MAX_BATCH_RESULTS
    ):

        raise InvalidRetrievalRequest(
            "Invalid maximum evidence count"
        )

    valid = [
        candidate
        for candidate in candidates
        if is_valid_candidate(
            candidate,
            provider=provider,
            session_id=session_id,
            publication_safe=publication_safe,
        )
    ]

    unique = deduplicate_candidates(valid)

    authorized = revalidate_ranked_candidates(
        unique,
        provider,
        session_id,
        publication_safe=publication_safe,
    )

    evidence = []

    for index, candidate in enumerate(
        authorized[:max_results],
        start=1,
    ):

        result = dict(candidate)

        result["source_id"] = f"S{index}"

        evidence.append(result)

    return evidence


# ============================================================
# Retriever configuration diagnostics
# ============================================================

def get_retriever_health() -> dict:

    return {
        "status": "configured",
        "embedding_model": (
            "sentence-transformers/all-MiniLM-L6-v2"
        ),
        "embedding_dimension": 384,
        "vector_store": "SQLite + NumPy",
        "retrieval_strategy": "hybrid_relevance",
        "default_top_k": DEFAULT_TOP_K,
        "maximum_top_k": MAX_RETRIEVAL_TOP_K,
        "maximum_vector_candidates": MAX_TOP_K,
        "default_min_similarity": DEFAULT_MIN_SIMILARITY,
        "default_max_chunks_per_source": (
            DEFAULT_MAX_CHUNKS_PER_SOURCE
        ),
        "research_categories": list(
            CATEGORY_QUERIES.keys()
        ),
        "category_count": len(CATEGORY_QUERIES),
        "ranking_weights": {
            "semantic": SEMANTIC_WEIGHT,
            "oauth": OAUTH_WEIGHT,
            "query": QUERY_WEIGHT,
            "category": CATEGORY_WEIGHT,
        },
        "session_aware": True,
        "publication_safe_retrieval": True,
        "source_diversity": True,
        "boilerplate_filtering": True,
        "duplicate_prevention": True,
        "final_authorization_validation": True,
        "external_vector_database_required": False,
        "paid_embedding_api_required": False,
        "llm_required": False,
        "checked_at": utc_now_iso(),
    }


# ============================================================
# Safe CLI diagnostics
# ============================================================

if __name__ == "__main__":

    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description=(
            "APM Integrations secure RAG retriever"
        )
    )

    parser.add_argument(
        "provider",
        nargs="?",
    )

    parser.add_argument(
        "--query",
        type=str,
    )

    parser.add_argument(
        "--category",
        choices=list(CATEGORY_QUERIES.keys()),
    )

    parser.add_argument(
        "--all-categories",
        action="store_true",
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
        "--top-k",
        type=int,
        default=DEFAULT_TOP_K,
    )

    parser.add_argument(
        "--min-similarity",
        type=float,
        default=DEFAULT_MIN_SIMILARITY,
    )

    parser.add_argument(
        "--max-per-source",
        type=int,
        default=DEFAULT_MAX_CHUNKS_PER_SOURCE,
    )

    args = parser.parse_args()

    try:

        if args.health:

            result = get_retriever_health()

        elif not args.provider:

            parser.error(
                "Provider name is required"
            )

        elif args.all_categories:

            result = retrieve_research_categories(
                provider=args.provider,
                publication_safe=args.publication_safe,
                max_results=args.top_k,
                min_similarity=args.min_similarity,
                max_chunks_per_source=args.max_per_source,
            )

        elif args.category:

            query = (
                args.query
                or get_category_query(
                    args.category,
                    args.provider,
                )
            )

            result = retrieve_with_diagnostics(
                provider=args.provider,
                query=query,
                category=args.category,
                top_k=args.top_k,
                publication_safe=args.publication_safe,
                min_similarity=args.min_similarity,
                max_chunks_per_source=args.max_per_source,
            )

        elif args.query:

            result = retrieve_with_diagnostics(
                provider=args.provider,
                query=args.query,
                top_k=args.top_k,
                publication_safe=args.publication_safe,
                min_similarity=args.min_similarity,
                max_chunks_per_source=args.max_per_source,
            )

        else:

            parser.error(
                "Provide --query, --category "
                "or --all-categories"
            )

        print(
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
                default=str,
            )
        )

    except Exception as exc:

        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error": (
                        str(exc)
                        if isinstance(exc, RetrievalError)
                        else "Retrieval operation failed"
                    ),
                },
                indent=2,
            )
        )

        sys.exit(1)
