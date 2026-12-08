
"""
APM Integrations
Phase 5B - Session-aware research service.

Compatible with:
    app.agents.state
    app.agents.workflow
    app.rag.domain_registry
    app.guides.service

Uses existing SQLite storage.
No additional paid dependencies.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from app.config import DATABASE_PATH
from app.database import init_db

from app.agents.state import (
    create_research_state,
    mark_session_validated,
)

from app.agents.workflow import (
    research_graph,
    validate_active_evidence,
)

from app.agents.evidence import (
    validate_claim_evidence,
)

from app.rag.domain_registry import (
    normalize_provider_name,
    normalize_source_url,
    validate_session_id,
    classify_source,
    get_source_decision,
    is_curated_official_source,
)


# ============================================================
# Configuration
# ============================================================

SERVICE_VERSION = "2.1"

DEFAULT_QUESTION = (
    "Generate a complete OAuth integration guide for "
    "an AI agent builder, including setup requirements, "
    "permissions, approval, effort and limitations."
)

DEFAULT_SESSION_TTL_HOURS = 168
MAX_SESSION_TTL_HOURS = 720

MAX_PROVIDER_LENGTH = 100
MAX_QUESTION_LENGTH = 2000

MAX_RECOVERY_ATTEMPTS = 6
MAX_REPORT_BYTES = 10 * 1024 * 1024

DATABASE_TIMEOUT = 30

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

REQUIRED_PUBLICATION_CATEGORIES = {
    "app_registration",
    "oauth_flow",
    "permissions",
}


# ============================================================
# Exceptions
# ============================================================

class ResearchServiceError(Exception):
    """Base research service exception."""


class ResearchValidationError(
    ResearchServiceError,
    ValueError,
):
    """Invalid research request."""


class SessionAuthenticationError(
    ResearchServiceError,
):
    """Invalid, missing or expired session."""


class ResearchAuthorizationError(
    ResearchServiceError,
):
    """Evidence authorization failure."""


class ResearchExecutionError(
    ResearchServiceError,
):
    """Research workflow execution failure."""


class PublicationPolicyError(
    ResearchServiceError,
):
    """Publication policy violation."""


# ============================================================
# Timestamp utilities
# ============================================================

def utc_now():

    return datetime.now(timezone.utc)


def utc_now_iso():

    return utc_now().isoformat()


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


def timestamp_is_active(value):

    parsed = parse_timestamp(value)

    return (
        parsed is not None
        and parsed > utc_now()
    )


# ============================================================
# SQLite connection
# ============================================================

@contextmanager
def session_connection():

    connection = sqlite3.connect(
        str(DATABASE_PATH),
        timeout=DATABASE_TIMEOUT,
    )

    connection.row_factory = sqlite3.Row

    try:

        connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        connection.execute(
            "PRAGMA busy_timeout = 30000"
        )

        yield connection

        connection.commit()

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


# ============================================================
# Session registry
# ============================================================

def initialize_session_registry():

    with session_connection() as connection:

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS research_sessions (
                session_hash TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_used_at TEXT,
                revoked_at TEXT,
                active INTEGER NOT NULL DEFAULT 1,

                CHECK (active IN (0, 1))
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS
                ix_research_sessions_expiry
            ON research_sessions (
                active,
                expires_at
            )
            """
        )


def hash_research_session(session_id):

    validate_session_id(session_id)

    return hashlib.sha256(
        session_id.encode("utf-8")
    ).hexdigest()


# ============================================================
# Create session
# ============================================================

def create_research_session(
    ttl_hours=DEFAULT_SESSION_TTL_HOURS,
):

    if (
        isinstance(ttl_hours, bool)
        or not isinstance(ttl_hours, int)
        or not 1 <= ttl_hours <= MAX_SESSION_TTL_HOURS
    ):

        raise ResearchValidationError(
            "Invalid session lifetime"
        )

    initialize_session_registry()

    session_id = secrets.token_urlsafe(32)

    session_hash = hash_research_session(
        session_id
    )

    created_at = utc_now()

    expires_at = created_at + timedelta(
        hours=ttl_hours
    )

    with session_connection() as connection:

        connection.execute(
            """
            INSERT INTO research_sessions (
                session_hash,
                created_at,
                expires_at,
                active
            )
            VALUES (?, ?, ?, 1)
            """,
            (
                session_hash,
                created_at.isoformat(),
                expires_at.isoformat(),
            ),
        )

    return {
        "session_id": session_id,
        "token_type": "Bearer",
        "created_at": created_at.isoformat(),
        "expires_at": expires_at.isoformat(),
        "expires_in": ttl_hours * 3600,
        "active": True,
    }


# ============================================================
# Authenticate session
# ============================================================

def authenticate_research_session(
    session_id,
    *,
    touch=True,
):

    if not session_id:

        raise SessionAuthenticationError(
            "Research session is required"
        )

    try:

        session_hash = hash_research_session(
            session_id
        )

    except Exception:

        raise SessionAuthenticationError(
            "Invalid research session"
        ) from None

    initialize_session_registry()

    with session_connection() as connection:

        row = connection.execute(
            """
            SELECT
                created_at,
                expires_at,
                revoked_at,
                active

            FROM research_sessions

            WHERE session_hash = ?
            """,
            (session_hash,),
        ).fetchone()

        if (
            row is None
            or not row["active"]
            or row["revoked_at"] is not None
            or not timestamp_is_active(
                row["expires_at"]
            )
        ):

            raise SessionAuthenticationError(
                "Research session is invalid or expired"
            )

        if touch:

            updated = connection.execute(
                """
                UPDATE research_sessions

                SET last_used_at = ?

                WHERE session_hash = ?
                  AND active = 1
                  AND revoked_at IS NULL
                  AND expires_at > ?
                """,
                (
                    utc_now_iso(),
                    session_hash,
                    utc_now_iso(),
                ),
            )

            if updated.rowcount != 1:

                raise SessionAuthenticationError(
                    "Research session is no longer active"
                )

        return {
            "authenticated": True,
            "active": True,
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
        }


# ============================================================
# Revoke session
# ============================================================

def revoke_research_session(session_id):

    authenticate_research_session(
        session_id,
        touch=False,
    )

    session_hash = hash_research_session(
        session_id
    )

    init_db()

    revoked_at = utc_now_iso()

    with session_connection() as connection:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        cursor = connection.execute(
            """
            UPDATE research_sessions

            SET
                active = 0,
                revoked_at = ?

            WHERE session_hash = ?
              AND active = 1
            """,
            (
                revoked_at,
                session_hash,
            ),
        )

        revoked = cursor.rowcount > 0

        connection.execute(
            """
            UPDATE approved_sources

            SET active = 0

            WHERE session_hash = ?
            """,
            (session_hash,),
        )

        deleted = connection.execute(
            """
            DELETE FROM session_document_chunks

            WHERE session_hash = ?
            """,
            (session_hash,),
        ).rowcount

    return {
        "status": (
            "revoked"
            if revoked
            else "inactive"
        ),
        "active": False,
        "deleted_session_chunks": deleted,
        "revoked_at": revoked_at,
    }


# ============================================================
# Session cleanup
# ============================================================

def cleanup_research_sessions():

    init_db()

    initialize_session_registry()

    now = utc_now_iso()

    with session_connection() as connection:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        expired = connection.execute(
            """
            UPDATE research_sessions

            SET active = 0

            WHERE active = 1
              AND expires_at <= ?
            """,
            (now,),
        ).rowcount

        connection.execute(
            """
            UPDATE approved_sources

            SET active = 0

            WHERE session_hash IN (
                SELECT session_hash
                FROM research_sessions
                WHERE active = 0
            )
            """
        )

        deleted_chunks = connection.execute(
            """
            DELETE FROM session_document_chunks

            WHERE session_hash IN (
                SELECT session_hash
                FROM research_sessions
                WHERE active = 0
            )
            """
        ).rowcount

        deleted_sessions = connection.execute(
            """
            DELETE FROM research_sessions

            WHERE active = 0
            """
        ).rowcount

    return {
        "status": "success",
        "expired_sessions": expired,
        "deleted_sessions": deleted_sessions,
        "deleted_session_chunks": deleted_chunks,
        "cleaned_at": utc_now_iso(),
    }


# ============================================================
# Research request validation
# ============================================================

def validate_research_request(
    provider,
    question=DEFAULT_QUESTION,
    *,
    force_refresh=False,
    publication_safe=False,
    max_recovery_attempts=2,
):

    if not isinstance(provider, str):

        raise ResearchValidationError(
            "Provider must be a string"
        )

    provider = provider.strip()

    if not 1 <= len(provider) <= MAX_PROVIDER_LENGTH:

        raise ResearchValidationError(
            "Invalid provider name"
        )

    try:

        provider = normalize_provider_name(
            provider
        )

    except Exception:

        raise ResearchValidationError(
            "Invalid provider name"
        ) from None

    if not isinstance(question, str):

        raise ResearchValidationError(
            "Question must be a string"
        )

    question = question.strip()

    if not 1 <= len(question) <= MAX_QUESTION_LENGTH:

        raise ResearchValidationError(
            "Invalid research question"
        )

    if not isinstance(force_refresh, bool):

        raise ResearchValidationError(
            "force_refresh must be boolean"
        )

    if not isinstance(publication_safe, bool):

        raise ResearchValidationError(
            "publication_safe must be boolean"
        )

    if (
        isinstance(max_recovery_attempts, bool)
        or not isinstance(max_recovery_attempts, int)
        or not 0 <= max_recovery_attempts <= MAX_RECOVERY_ATTEMPTS
    ):

        raise ResearchValidationError(
            "Invalid recovery attempt limit"
        )

    return {
        "provider": provider,
        "question": question,
        "force_refresh": force_refresh,
        "publication_safe": publication_safe,
        "max_recovery_attempts": (
            max_recovery_attempts
        ),
    }


# ============================================================
# Build authorized LangGraph state
# ============================================================

def build_authorized_research_state(
    provider,
    question=DEFAULT_QUESTION,
    force_refresh=False,
    *,
    session_id=None,
    publication_safe=False,
    research_purpose="live_research",
    research_mode=None,
    requested_categories=None,
    max_recovery_attempts=2,
):

    if research_purpose not in {
        "live_research",
        "prebuilt_guide",
    }:

        raise ResearchValidationError(
            "Invalid research purpose"
        )

    if research_purpose == "prebuilt_guide":

        publication_safe = True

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

    authorization = None

    if session_id is not None:

        authorization = authenticate_research_session(
            session_id
        )

    # Signature confirmed by your diagnostic output.

    state = create_research_state(
        provider=validated["provider"],
        question=validated["question"],
        force_refresh=validated["force_refresh"],
        session_id=session_id,
        publication_safe=publication_safe,
        research_mode=research_mode,
        research_purpose=research_purpose,
        requested_categories=requested_categories,
        max_recovery_attempts=max_recovery_attempts,
    )

    if authorization is not None:

        # Signature confirmed by your diagnostic output.

        state.update(
            mark_session_validated(
                state,
                expires_at=authorization["expires_at"],
            )
        )

    return state


# ============================================================
# Sensitive field filtering
# ============================================================

PRIVATE_FIELD_NAMES = {
    "session_id",
    "session_hash",
    "session_token",
    "authorization",
    "authorization_context",
    "access_token",
    "refresh_token",
    "client_secret",
    "api_key",
    "password",
    "embedding",
    "approved_source_id",
    "approval_confirmed_at",
    "raw_response",
    "traceback",
    "stack_trace",
}


def remove_private_fields(value):

    if isinstance(value, dict):

        return {
            key: remove_private_fields(item)

            for key, item in value.items()

            if isinstance(key, str)

            and key.lower() not in PRIVATE_FIELD_NAMES
        }

    if isinstance(value, (list, tuple)):

        return [
            remove_private_fields(item)
            for item in value
        ]

    return value


def redact_session_token(
    value,
    session_id,
):

    if not session_id:

        return value

    if isinstance(value, str):

        return value.replace(
            session_id,
            "[REDACTED]",
        )

    if isinstance(value, (list, tuple)):

        return [
            redact_session_token(
                item,
                session_id,
            )
            for item in value
        ]

    if isinstance(value, dict):

        return {
            key.replace(
                session_id,
                "[REDACTED]",
            ): redact_session_token(
                item,
                session_id,
            )

            for key, item in value.items()
        }

    return value


# ============================================================
# Report serialization
# ============================================================

def serialize_research_report(
    report,
    *,
    session_id=None,
):

    if not isinstance(report, dict):

        raise ResearchExecutionError(
            "Invalid research report"
        )

    result = remove_private_fields(
        deepcopy(report)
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

    except (TypeError, ValueError):

        raise ResearchExecutionError(
            "Research report is not serializable"
        ) from None

    if len(encoded) > MAX_REPORT_BYTES:

        raise ResearchExecutionError(
            "Research report exceeds size limit"
        )

    return result


# ============================================================
# Validate report citations
# ============================================================

def validate_report_citations(report):

    sources = report.get("sources", [])

    claims = report.get("claims", [])

    if (
        not isinstance(sources, list)
        or not isinstance(claims, list)
    ):

        raise ResearchExecutionError(
            "Invalid evidence structure"
        )

    source_map = {}

    for source in sources:

        if not isinstance(source, dict):

            raise ResearchExecutionError(
                "Invalid source structure"
            )

        source_id = source.get("source_id")

        if (
            not isinstance(source_id, str)
            or not source_id
            or source_id in source_map
        ):

            raise ResearchExecutionError(
                "Invalid or duplicate source identifier"
            )

        source_map[source_id] = source

    for claim in claims:

        if not isinstance(claim, dict):

            raise ResearchExecutionError(
                "Invalid claim structure"
            )

        if claim.get("status") != "SUPPORTED":

            continue

        valid, _ = validate_claim_evidence(
            claim,
            source_map,
        )

        if not valid:

            raise ResearchExecutionError(
                "Supported claim has invalid evidence"
            )

    return True


# ============================================================
# Publication policy
# ============================================================

def validate_publication_report(
    report,
    *,
    require_eligible=False,
):

    if report.get("publication_safe") is not True:

        raise PublicationPolicyError(
            "Report was not generated in publication mode"
        )

    if report.get("contains_session_evidence"):

        raise PublicationPolicyError(
            "Publication report contains session evidence"
        )

    if report.get("unconfirmed_candidates"):

        raise PublicationPolicyError(
            "Publication report contains unconfirmed sources"
        )

    provider = normalize_provider_name(
        report["provider"]
    )

    for source in report.get("sources", []):

        if (
            source.get("trust_status") != "official"
            or source.get("storage_scope") != "shared"
            or source.get("official") is not True
            or source.get("publication_eligible") is not True
        ):

            raise PublicationPolicyError(
                "Non-public evidence detected"
            )

        urls = [
            source.get("source_url"),
            source.get("original_source_url"),
        ]

        if not urls[0]:

            raise PublicationPolicyError(
                "Missing publication source URL"
            )

        for url in urls:

            if url is None:
                continue

            if not is_curated_official_source(
                provider,
                url,
            ):

                raise PublicationPolicyError(
                    "Publication source is not official"
                )

    validate_report_citations(report)

    if require_eligible:

        if report.get("status") not in SUCCESS_STATUSES:

            raise PublicationPolicyError(
                "Research report cannot be published"
            )

        if report.get("publication_eligible") is not True:

            raise PublicationPolicyError(
                "Publication requirements not satisfied"
            )

        if not report.get("sources"):

            raise PublicationPolicyError(
                "Publication report has no evidence"
            )

        supported_categories = {
            claim.get("category")

            for claim in report.get("claims", [])

            if claim.get("status") == "SUPPORTED"
        }

        if not REQUIRED_PUBLICATION_CATEGORIES.issubset(
            supported_categories
        ):

            raise PublicationPolicyError(
                "Required publication categories are missing"
            )

    return True


# ============================================================
# Final report authorization
# ============================================================

def revalidate_research_report(
    report,
    *,
    session_id=None,
    internal_state=None,
):

    if session_id is not None:

        authenticate_research_session(
            session_id,
            touch=False,
        )

    if report.get("publication_safe"):

        if session_id is not None:

            raise PublicationPolicyError(
                "Publication report cannot use a session"
            )

        validate_publication_report(
            report
        )

    provider = normalize_provider_name(
        report["provider"]
    )

    sources = report.get("sources", [])

    contains_private = False

    for source in sources:

        url = normalize_source_url(
            source["source_url"]
        )

        trust = source.get("trust_status")

        scope = source.get("storage_scope")

        if trust == "official":

            if (
                scope != "shared"
                or source.get("official") is not True
            ):

                raise ResearchAuthorizationError(
                    "Invalid official evidence metadata"
                )

            urls = [
                url,
                source.get("original_source_url"),
            ]

            for checked_url in urls:

                if checked_url is None:
                    continue

                if not is_curated_official_source(
                    provider,
                    checked_url,
                ):

                    raise ResearchAuthorizationError(
                        "Official source authorization changed"
                    )

                if session_id is not None:

                    decision = classify_source(
                        provider,
                        checked_url,
                        session_id=session_id,
                        resolve_dns=False,
                    )

                    if decision.get(
                        "trust_status"
                    ) != "official":

                        raise ResearchAuthorizationError(
                            "Official source is no longer eligible"
                        )

        elif trust == "user_confirmed":

            contains_private = True

            if (
                session_id is None
                or scope != "session"
                or source.get("official") is not False
                or source.get("publication_eligible") is not False
            ):

                raise ResearchAuthorizationError(
                    "Invalid session evidence metadata"
                )

            decision = get_source_decision(
                provider,
                url,
                session_id,
            )

            if (
                not decision
                or decision.get("trust_status")
                    != "user_confirmed"
                or not decision.get("active")
                or not timestamp_is_active(
                    decision.get("expires_at")
                )
                or not timestamp_is_active(
                    source.get("expires_at")
                )
            ):

                raise ResearchAuthorizationError(
                    "Source approval expired or was revoked"
                )

        else:

            raise ResearchAuthorizationError(
                "Untrusted evidence detected"
            )

    if bool(
        report.get("contains_session_evidence")
    ) != contains_private:

        raise ResearchAuthorizationError(
            "Inconsistent report trust metadata"
        )

    if contains_private and internal_state is None:

        raise ResearchAuthorizationError(
            "Private report requires internal workflow state"
        )

    if internal_state is not None:

        if internal_state.get("session_id") != session_id:

            raise ResearchAuthorizationError(
                "Workflow session mismatch"
            )

        evidence = internal_state.get(
            "evidence",
            [],
        )

        evidence_map = {
            item["source_id"]: item
            for item in evidence
        }

        # Bind returned evidence to the original
        # internal workflow evidence.

        for source in sources:

            original = evidence_map.get(
                source.get("source_id")
            )

            if original is None:

                raise ResearchAuthorizationError(
                    "Report source missing from workflow evidence"
                )

            for field in (
                "source_url",
                "trust_status",
                "storage_scope",
                "retrieved_at",
            ):

                if source.get(field) != original.get(field):

                    raise ResearchAuthorizationError(
                        "Report evidence metadata changed"
                    )

            source_content = (
                source.get("content")
                or source.get("evidence")
            )

            original_content = (
                original.get("content")
                or original.get("evidence")
            )

            if (
                not isinstance(source_content, str)
                or source_content != original_content
            ):

                raise ResearchAuthorizationError(
                    "Report evidence content changed"
                )

            if source.get("storage_scope") == "session":

                if source.get("id") != original.get("id"):

                    raise ResearchAuthorizationError(
                        "Private evidence identifier changed"
                    )

        try:

            # Signature confirmed by your diagnostic:
            # validate_active_evidence(state, evidence)

            validate_active_evidence(
                internal_state,
                evidence,
            )

        except Exception:

            raise ResearchAuthorizationError(
                "Workflow evidence is no longer authorized"
            ) from None

    validate_report_citations(report)

    return True


# ============================================================
# Execute LangGraph research
# ============================================================

def execute_research(
    provider,
    question=DEFAULT_QUESTION,
    force_refresh=False,
    *,
    session_id=None,
    publication_safe=False,
    research_purpose="live_research",
    research_mode=None,
    requested_categories=None,
    max_recovery_attempts=2,
):

    init_db()

    state = build_authorized_research_state(
        provider,
        question,
        force_refresh,
        session_id=session_id,
        publication_safe=publication_safe,
        research_purpose=research_purpose,
        research_mode=research_mode,
        requested_categories=requested_categories,
        max_recovery_attempts=max_recovery_attempts,
    )

    try:

        result = research_graph.invoke(
            state,
            config={
                "recursion_limit": 100,
            },
        )

    except ResearchServiceError:

        raise

    except Exception as exc:

        raise ResearchExecutionError(
            "Research workflow execution failed"
        ) from exc

    report = result.get("report")

    if not isinstance(report, dict):

        raise ResearchExecutionError(
            "Research workflow returned no report"
        )

    if report.get("provider") != state["provider"]:

        raise ResearchExecutionError(
            "Research provider mismatch"
        )

    status = report.get("status")

    if status not in VALID_REPORT_STATUSES:

        raise ResearchExecutionError(
            "Invalid research report status"
        )

    if state.get("publication_safe"):

        validate_publication_report(
            report
        )

    if status in SUCCESS_STATUSES:

        revalidate_research_report(
            report,
            session_id=session_id,
            internal_state=result,
        )

    else:

        if report.get("claims") or report.get("sources"):

            raise ResearchAuthorizationError(
                "Unsuccessful report contains research evidence"
            )

        if session_id is not None:

            authenticate_research_session(
                session_id,
                touch=False,
            )

    # Internal result must never be returned
    # directly from a FastAPI endpoint.

    return {
        "report": report,
        "internal_state": result,
    }


# ============================================================
# Backward-compatible research interface
# ============================================================

def run_research(
    provider,
    question=DEFAULT_QUESTION,
    force_refresh=False,
    *,
    session_id=None,
    publication_safe=False,
    research_purpose="live_research",
    research_mode=None,
    requested_categories=None,
    max_recovery_attempts=2,
):

    execution = execute_research(
        provider,
        question,
        force_refresh,
        session_id=session_id,
        publication_safe=publication_safe,
        research_purpose=research_purpose,
        research_mode=research_mode,
        requested_categories=requested_categories,
        max_recovery_attempts=max_recovery_attempts,
    )

    report = execution["report"]

    if report.get("status") in SUCCESS_STATUSES:

        revalidate_research_report(
            report,
            session_id=session_id,
            internal_state=execution["internal_state"],
        )

    return serialize_research_report(
        report,
        session_id=session_id,
    )


# ============================================================
# Publication-only research
# ============================================================

def run_publication_research(
    provider,
    question=DEFAULT_QUESTION,
    force_refresh=False,
    *,
    max_recovery_attempts=2,
):

    return run_research(
        provider,
        question,
        force_refresh,
        session_id=None,
        publication_safe=True,
        research_purpose="prebuilt_guide",
        max_recovery_attempts=max_recovery_attempts,
    )


# ============================================================
# Service health
# ============================================================

def get_research_service_health():

    initialize_session_registry()

    with session_connection() as connection:

        active = connection.execute(
            """
            SELECT COUNT(*)

            FROM research_sessions

            WHERE active = 1
              AND revoked_at IS NULL
              AND expires_at > ?
            """,
            (utc_now_iso(),),
        ).fetchone()[0]

    return {
        "status": "configured",
        "service_version": SERVICE_VERSION,
        "session_registry": "sqlite",
        "server_issued_sessions": True,
        "session_tokens_stored_as_hashes": True,
        "active_sessions": active,
        "session_authentication": True,
        "session_revocation": True,
        "publication_safe_research": True,
        "final_authorization_checks": True,
        "default_session_ttl_hours": (
            DEFAULT_SESSION_TTL_HOURS
        ),
        "maximum_session_ttl_hours": (
            MAX_SESSION_TTL_HOURS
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
        description="APM research service"
    )

    parser.add_argument(
        "--health",
        action="store_true",
    )

    parser.add_argument(
        "--cleanup",
        action="store_true",
    )

    args = parser.parse_args()

    if args.cleanup:

        result = cleanup_research_sessions()

    else:

        result = get_research_service_health()

    print(
        json.dumps(
            result,
            indent=2,
        )
    )
