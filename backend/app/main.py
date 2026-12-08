
"""
APM Integrations
Phase 5B - FastAPI application.

Features:
    - Server-issued research sessions
    - Bearer token authentication
    - Dynamic source discovery
    - Source confirmation and rejection
    - Session-scoped source management
    - Session-aware integration research
    - Publication-safe guide access
    - Request validation
    - In-memory rate limiting
    - Research concurrency limits
    - Configurable CORS
    - Safe error responses
    - Backward-compatible API endpoints

No additional paid dependencies.
"""

from __future__ import annotations

import logging
import os
import time

from collections import defaultdict, deque
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Lock, BoundedSemaphore
from typing import Annotated

from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    Request,
    Response,
    Query,
)

from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

from pydantic import (
    BaseModel,
    Field,
    ConfigDict,
)

from sqlalchemy.orm import Session

from app.config import (
    NVIDIA_API_KEY,
    NVIDIA_MODEL,
)

from app.database import (
    init_db,
    get_db,
    SessionLocal,
    delete_session_document_chunks,
)

from app.providers import (
    seed_providers,
    search_providers,
    get_provider,
)

from app.llm import ask_nemotron

from app.rag.domain_registry import (
    normalize_provider_name,
    normalize_source_url,
    confirm_sources,
    reject_source,
    revoke_source,
    list_session_sources,
    classify_source,
    SourceRegistryError,
)

from app.rag.discovery import discover_sources

from app.rag.ingestion import ingest_provider

from app.rag.retriever import retrieve_documents

from app.guides.registry import (
    list_prebuilt_providers,
    resolve_provider_slug,
)

from app.guides.service import (
    research_integration,
    inspect_guide_cache,
    get_provider_identity,
    load_eligible_cached_guide,
    build_cached_response,
    get_guide_service_health,
    GuideServiceError,
)

from app.services.research_service import (
    DEFAULT_QUESTION,
    ResearchServiceError,
    ResearchValidationError,
    SessionAuthenticationError,
    ResearchAuthorizationError,
    ResearchExecutionError,
    PublicationPolicyError,
    initialize_session_registry,
    create_research_session,
    authenticate_research_session,
    revoke_research_session,
    run_research,
    remove_private_fields,
    redact_session_token,
    get_research_service_health,
)


# ============================================================
# Configuration
# ============================================================

logger = logging.getLogger(__name__)

APP_NAME = "APM Integrations"

APP_VERSION = "2.0.0"

MAX_REQUEST_BYTES = 64 * 1024

MAX_CONCURRENT_RESEARCH = 2

MAX_RATE_LIMIT_BUCKETS = 10000

RATE_LIMIT_WINDOW = 60

RATE_LIMITS = {
    "general": 120,
    "session": 5,
    "discovery": 8,
    "confirmation": 15,
    "research": 4,
    "retrieval": 15,
    "admin": 3,
}

DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
]


def env_flag(name, default=False):

    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


ENABLE_ADMIN_ENDPOINTS = env_flag(
    "ENABLE_ADMIN_ENDPOINTS",
    False,
)

ENABLE_SESSION_SOURCE_RESEARCH = env_flag(
    "ENABLE_SESSION_SOURCE_RESEARCH",
    False,
)

ENABLE_LIVE_RESEARCH = env_flag(
    "ENABLE_LIVE_RESEARCH",
    True,
)

ADMIN_API_KEY = os.getenv(
    "APM_ADMIN_API_KEY",
    "",
)

configured_origins = os.getenv(
    "APM_CORS_ORIGINS",
    "",
)

CORS_ORIGINS = (
    [
        origin.strip().rstrip("/")
        for origin in configured_origins.split(",")
        if origin.strip()
    ]
    if configured_origins.strip()
    else DEFAULT_CORS_ORIGINS
)

if "*" in CORS_ORIGINS:

    raise RuntimeError(
        "Wildcard CORS origins are not permitted"
    )


# ============================================================
# Application lifespan
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("Initializing APM Integrations")

    init_db()

    initialize_session_registry()

    with SessionLocal() as db:

        try:

            seed_providers(db)

            db.commit()

        except Exception:

            db.rollback()

            raise

    logger.info("Application initialization completed")

    yield

    logger.info("APM Integrations shutting down")


# ============================================================
# FastAPI initialization
# ============================================================

app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    description=(
        "Evidence-grounded OAuth integration research "
        "for AI agent builders."
    ),
    lifespan=lifespan,
)

frontend_path = os.getenv("APM_FRONTEND_DIST")
frontend_dist = Path(frontend_path).resolve() if frontend_path else None
if frontend_dist is not None:
    if not (frontend_dist / "index.html").is_file():
        raise RuntimeError("APM_FRONTEND_DIST must point to a built Vite frontend")
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="frontend-assets")


# ============================================================
# Rate limiting
# ============================================================

class RateLimiter:

    """
    Thread-safe sliding-window rate limiter.

    Intended for a single-process deployment.
    """

    def __init__(self):

        self.buckets = defaultdict(deque)

        self.lock = Lock()

        self.last_cleanup = time.monotonic()

    def cleanup(self, now):

        expired = []

        for key, timestamps in self.buckets.items():

            while (
                timestamps
                and now - timestamps[0]
                >= RATE_LIMIT_WINDOW
            ):

                timestamps.popleft()

            if not timestamps:

                expired.append(key)

        for key in expired:

            self.buckets.pop(key, None)

        self.last_cleanup = now

    def check(self, identity, category):

        now = time.monotonic()

        limit = RATE_LIMITS.get(
            category,
            RATE_LIMITS["general"],
        )

        key = (identity, category)

        with self.lock:

            if now - self.last_cleanup >= 60:

                self.cleanup(now)

            if (
                key not in self.buckets
                and len(self.buckets)
                >= MAX_RATE_LIMIT_BUCKETS
            ):

                self.cleanup(now)

                if (
                    len(self.buckets)
                    >= MAX_RATE_LIMIT_BUCKETS
                ):

                    raise HTTPException(
                        status_code=503,
                        detail="Server temporarily busy",
                    )

            timestamps = self.buckets[key]

            while (
                timestamps
                and now - timestamps[0]
                >= RATE_LIMIT_WINDOW
            ):

                timestamps.popleft()

            if len(timestamps) >= limit:

                retry_after = max(
                    1,
                    int(
                        RATE_LIMIT_WINDOW
                        - (now - timestamps[0])
                    ) + 1,
                )

                raise HTTPException(
                    status_code=429,
                    detail=(
                        "Too many requests. "
                        "Please try again later."
                    ),
                    headers={
                        "Retry-After": str(retry_after)
                    },
                )

            timestamps.append(now)


rate_limiter = RateLimiter()

research_slots = BoundedSemaphore(
    MAX_CONCURRENT_RESEARCH
)


def get_client_identity(request: Request):

    # Do not trust arbitrary X-Forwarded-For headers.

    if request.client:

        return request.client.host

    return "unknown-client"


def enforce_rate_limit(
    request: Request,
    category="general",
):

    rate_limiter.check(
        get_client_identity(request),
        category,
    )


@contextmanager
def research_capacity():

    acquired = research_slots.acquire(
        blocking=False
    )

    if not acquired:

        raise HTTPException(
            status_code=503,
            detail=(
                "Research capacity reached. "
                "Please retry shortly."
            ),
            headers={
                "Retry-After": "10"
            },
        )

    try:

        yield

    finally:

        research_slots.release()


# ============================================================
# Request size middleware
# ============================================================

class RequestSizeMiddleware:

    """
    Enforces actual request body size, including
    requests without a Content-Length header.
    """

    def __init__(self, app, max_bytes):

        self.app = app

        self.max_bytes = max_bytes

    async def __call__(
        self,
        scope,
        receive,
        send,
    ):

        if scope["type"] != "http":

            await self.app(
                scope,
                receive,
                send,
            )

            return

        if scope["method"] not in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:

            await self.app(
                scope,
                receive,
                send,
            )

            return

        body = bytearray()

        while True:

            message = await receive()

            if message["type"] == "http.disconnect":

                return

            if message["type"] != "http.request":

                continue

            body.extend(
                message.get("body", b"")
            )

            if len(body) > self.max_bytes:

                response = JSONResponse(
                    status_code=413,
                    content={
                        "detail": "Request body too large"
                    },
                )

                await response(
                    scope,
                    receive,
                    send,
                )

                return

            if not message.get("more_body", False):

                break

        delivered = False

        async def replay_receive():

            nonlocal delivered

            if not delivered:

                delivered = True

                return {
                    "type": "http.request",
                    "body": bytes(body),
                    "more_body": False,
                }

            return await receive()

        await self.app(
            scope,
            replay_receive,
            send,
        )


app.add_middleware(
    RequestSizeMiddleware,
    max_bytes=MAX_REQUEST_BYTES,
)


# ============================================================
# Security middleware
# ============================================================

@app.middleware("http")
async def security_middleware(
    request: Request,
    call_next,
):

    try:

        enforce_rate_limit(
            request,
            "general",
        )

    except HTTPException as exc:

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.detail
            },
            headers=exc.headers,
        )

    response = await call_next(request)

    response.headers[
        "X-Content-Type-Options"
    ] = "nosniff"

    response.headers[
        "Referrer-Policy"
    ] = "no-referrer"

    response.headers[
        "X-Frame-Options"
    ] = "DENY"

    if request.url.path.startswith("/api/"):

        # Prevent browsers and intermediary caches
        # from storing session-specific API responses.

        response.headers[
            "Cache-Control"
        ] = "no-store"

        response.headers[
            "Pragma"
        ] = "no-cache"

    return response


# CORS added after other middleware so that
# application responses receive CORS headers.

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=[
        "GET",
        "POST",
        "DELETE",
        "OPTIONS",
    ],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Admin-Key",
    ],
    expose_headers=[
        "Retry-After",
    ],
    max_age=600,
)


# ============================================================
# Safe exception handling
# ============================================================

@app.exception_handler(SessionAuthenticationError)
async def session_error_handler(
    request: Request,
    exc: SessionAuthenticationError,
):

    return JSONResponse(
        status_code=401,
        content={
            "detail": (
                "Invalid, expired or revoked "
                "research session"
            ),
            "code": "SESSION_INVALID",
        },
        headers={
            "WWW-Authenticate": "Bearer",
            "Cache-Control": "no-store",
        },
    )


@app.exception_handler(ResearchValidationError)
async def validation_error_handler(
    request: Request,
    exc: ResearchValidationError,
):

    return JSONResponse(
        status_code=400,
        content={
            "detail": "Invalid research request",
            "code": "INVALID_RESEARCH_REQUEST",
        },
    )


@app.exception_handler(ResearchAuthorizationError)
async def authorization_error_handler(
    request: Request,
    exc: ResearchAuthorizationError,
):

    return JSONResponse(
        status_code=403,
        content={
            "detail": (
                "Research evidence is no longer "
                "authorized. Please retry."
            ),
            "code": "EVIDENCE_NOT_AUTHORIZED",
        },
    )


@app.exception_handler(PublicationPolicyError)
async def publication_error_handler(
    request: Request,
    exc: PublicationPolicyError,
):

    return JSONResponse(
        status_code=403,
        content={
            "detail": "Publication policy rejected the report",
            "code": "PUBLICATION_POLICY_REJECTED",
        },
    )


@app.exception_handler(SourceRegistryError)
async def source_registry_error_handler(
    request: Request,
    exc: SourceRegistryError,
):

    return JSONResponse(
        status_code=400,
        content={
            "detail": (
                "Source request rejected by "
                "the source security policy"
            ),
            "code": "SOURCE_POLICY_REJECTED",
        },
    )


@app.exception_handler(ResearchServiceError)
async def research_error_handler(
    request: Request,
    exc: ResearchServiceError,
):

    logger.warning(
        "Research service request failed: %s",
        type(exc).__name__,
    )

    return JSONResponse(
        status_code=502,
        content={
            "detail": "Research service could not complete the request",
            "code": "RESEARCH_FAILED",
        },
    )


@app.exception_handler(GuideServiceError)
async def guide_error_handler(
    request: Request,
    exc: GuideServiceError,
):

    return JSONResponse(
        status_code=502,
        content={
            "detail": "Integration guide service failed",
            "code": "GUIDE_SERVICE_FAILED",
        },
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(
    request: Request,
    exc: Exception,
):

    logger.error(
        "Unhandled application error: %s",
        type(exc).__name__,
    )

    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "code": "INTERNAL_ERROR",
        },
    )


# ============================================================
# Authentication dependencies
# ============================================================

bearer_scheme = HTTPBearer(
    auto_error=False
)


def optional_session(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
):

    raw_header = request.headers.get(
        "Authorization"
    )

    if not raw_header:

        return None

    if credentials is None:

        raise SessionAuthenticationError(
            "Invalid authorization header"
        )

    if credentials.scheme.lower() != "bearer":

        raise SessionAuthenticationError(
            "Bearer authentication required"
        )

    session_id = credentials.credentials

    authenticate_research_session(
        session_id
    )

    return session_id


def required_session(
    session_id: Annotated[
        str | None,
        Depends(optional_session),
    ],
):

    if session_id is None:

        raise SessionAuthenticationError(
            "Research session required"
        )

    return session_id


def require_admin(request: Request):

    import secrets

    if (
        not ENABLE_ADMIN_ENDPOINTS
        or not ADMIN_API_KEY
    ):

        raise HTTPException(
            status_code=403,
            detail="Administrative endpoint disabled",
        )

    provided_key = request.headers.get(
        "X-Admin-Key",
        "",
    )

    if not secrets.compare_digest(
        provided_key.encode("utf-8"),
        ADMIN_API_KEY.encode("utf-8"),
    ):

        raise HTTPException(
            status_code=403,
            detail="Administrative authorization required",
        )

    enforce_rate_limit(
        request,
        "admin",
    )


# ============================================================
# Request schemas
# ============================================================

class StrictRequest(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class SessionCreateRequest(StrictRequest):

    ttl_hours: int = Field(
        default=168,
        ge=1,
        le=720,
    )


class ProviderRequest(StrictRequest):

    provider: str = Field(
        min_length=1,
        max_length=100,
    )


class DiscoveryRequest(ProviderRequest):

    max_sources: int = Field(
        default=5,
        ge=1,
        le=10,
    )


class SourceConfirmationRequest(ProviderRequest):

    urls: list[
        Annotated[
            str,
            Field(
                min_length=1,
                max_length=2048,
            ),
        ]
    ] = Field(
        min_length=1,
        max_length=10,
    )

    ttl_days: int = Field(
        default=7,
        ge=1,
        le=30,
    )

    acknowledge_external_processing: bool = False


class SourceDecisionRequest(ProviderRequest):

    url: str = Field(
        min_length=1,
        max_length=2048,
    )

    title: str | None = Field(
        default=None,
        max_length=300,
    )


class AgentResearchRequest(ProviderRequest):

    question: str = Field(
        default=DEFAULT_QUESTION,
        min_length=1,
        max_length=2000,
    )

    force_refresh: bool = False

    prefer_cache: bool = True

    allow_stale: bool = True

    max_recovery_attempts: int = Field(
        default=2,
        ge=0,
        le=2,
    )

    acknowledge_external_processing: bool = False


class IngestionRequest(ProviderRequest):

    force_refresh: bool = False


class RetrievalRequest(ProviderRequest):

    question: str = Field(
        min_length=1,
        max_length=2000,
    )

    top_k: int = Field(
        default=6,
        ge=1,
        le=12,
    )


class ResearchRequest(RetrievalRequest):

    pass


# ============================================================
# Response helpers
# ============================================================

def safe_payload(
    payload,
    session_id=None,
):

    result = remove_private_fields(
        payload
    )

    result = redact_session_token(
        result,
        session_id,
    )

    return result


def final_session_check(session_id):

    if session_id is not None:

        authenticate_research_session(
            session_id,
            touch=False,
        )


def normalize_provider_or_error(provider):

    try:

        return normalize_provider_name(
            provider
        )

    except Exception:

        raise HTTPException(
            status_code=400,
            detail="Invalid provider name",
        ) from None


def validate_research_access(
    session_id,
    acknowledge_external_processing=False,
):

    if not ENABLE_LIVE_RESEARCH:

        raise HTTPException(
            status_code=503,
            detail="Live research is currently disabled",
        )

    if session_id is not None:

        final_session_check(session_id)

        if not ENABLE_SESSION_SOURCE_RESEARCH:

            raise HTTPException(
                status_code=403,
                detail=(
                    "Session-source research is disabled "
                    "until security validation is completed"
                ),
            )

        if not acknowledge_external_processing:

            raise HTTPException(
                status_code=400,
                detail=(
                    "Acknowledge external model processing "
                    "before starting session research"
                ),
            )


def validate_confirmation_access(
    session_id,
    acknowledge_external_processing,
):

    final_session_check(session_id)

    if not ENABLE_SESSION_SOURCE_RESEARCH:

        raise HTTPException(
            status_code=403,
            detail="Session source confirmation is disabled",
        )

    if not acknowledge_external_processing:

        raise HTTPException(
            status_code=400,
            detail=(
                "External model processing "
                "acknowledgment required"
            ),
        )


def serialize_provider(provider):

    return {
        "id": provider.id,
        "name": provider.name,
        "category": provider.category,
        "description": provider.description,
        "documentation_url": (
            provider.documentation_url
        ),
    }


# ============================================================
# Root and health
# ============================================================

@app.get("/")
def root():

    if frontend_dist is not None:
        return FileResponse(frontend_dist / "index.html", headers={"Cache-Control": "no-cache"})

    return {
        "message": "APM Integrations API",
        "version": APP_VERSION,
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health")
def health():

    from sqlalchemy import text

    try:

        with SessionLocal() as db:

            db.execute(
                text("SELECT 1")
            )

    except Exception:

        raise HTTPException(
            status_code=503,
            detail="Database unavailable",
        ) from None

    return {
        "status": "healthy",
        "version": APP_VERSION,
        "database": "connected",
        "service": APP_NAME,
    }


@app.get("/api/llm-status")
def llm_status():

    return {
        "configured": bool(NVIDIA_API_KEY),
        "model": NVIDIA_MODEL,
        "provider": "NVIDIA",
        "live_research_enabled": (
            ENABLE_LIVE_RESEARCH
        ),
    }


@app.get("/api/system/status")
def system_status():

    return {
        "status": "configured",
        "version": APP_VERSION,

        "research": get_research_service_health(),

        "guides": get_guide_service_health(),

        "security": {
            "bearer_authentication": True,

            "session_source_research_enabled": (
                ENABLE_SESSION_SOURCE_RESEARCH
            ),

            "live_research_enabled": (
                ENABLE_LIVE_RESEARCH
            ),

            "admin_endpoints_enabled": (
                ENABLE_ADMIN_ENDPOINTS
                and bool(ADMIN_API_KEY)
            ),

            "rate_limiting": "in_memory",

            "rate_limit_window_seconds": (
                RATE_LIMIT_WINDOW
            ),

            "max_concurrent_research": (
                MAX_CONCURRENT_RESEARCH
            ),

            "max_request_bytes": (
                MAX_REQUEST_BYTES
            ),

            "external_processing_acknowledgment": True,
        },

        "llm": {
            "configured": bool(NVIDIA_API_KEY),
            "model": NVIDIA_MODEL,
        },
    }


# ============================================================
# Session endpoints
# ============================================================

@app.post(
    "/api/sessions",
    status_code=201,
)
def create_session_endpoint(
    request: Request,
    payload: SessionCreateRequest,
    response: Response,
):

    enforce_rate_limit(
        request,
        "session",
    )

    session = create_research_session(
        ttl_hours=payload.ttl_hours
    )

    response.headers[
        "Cache-Control"
    ] = "no-store"

    # This is the only endpoint intentionally
    # returning the raw newly issued token.

    return session


@app.get("/api/sessions/me")
def get_current_session(
    session_id: Annotated[
        str,
        Depends(required_session),
    ],
):

    result = authenticate_research_session(
        session_id,
        touch=False,
    )

    return safe_payload(
        result,
        session_id,
    )


@app.delete("/api/sessions/me")
def revoke_current_session(
    session_id: Annotated[
        str,
        Depends(required_session),
    ],
):

    result = revoke_research_session(
        session_id
    )

    return safe_payload(
        result,
        session_id,
    )


# ============================================================
# Provider library
# ============================================================

@app.get("/api/providers")
def providers_endpoint(
    search: str = Query(
        default="",
        max_length=100,
    ),
    db: Session = Depends(get_db),
):

    providers = search_providers(
        db,
        search,
    )

    return [
        serialize_provider(provider)
        for provider in providers
    ]


@app.get("/api/providers/{name}")
def provider_details_endpoint(
    name: str,
    db: Session = Depends(get_db),
):

    normalized = normalize_provider_or_error(
        name
    )

    provider = get_provider(
        db,
        normalized,
    )

    if provider is None:

        raise HTTPException(
            status_code=404,
            detail="Provider not found",
        )

    return serialize_provider(
        provider
    )


# ============================================================
# Dynamic source discovery
# ============================================================

def execute_discovery(
    provider,
    max_sources,
    session_id,
):

    provider = normalize_provider_or_error(
        provider
    )

    final_session_check(session_id)

    with research_capacity():

        result = discover_sources(
            provider,
            max_sources=max_sources,
            session_id=session_id,
        )

    final_session_check(session_id)

    return safe_payload(
        result,
        session_id,
    )


@app.get("/api/research/discover/{provider}")
def legacy_discovery_endpoint(
    provider: str,
    request: Request,
    session_id: Annotated[
        str | None,
        Depends(optional_session),
    ],
    max_sources: int = Query(
        default=5,
        ge=1,
        le=10,
    ),
):

    enforce_rate_limit(
        request,
        "discovery",
    )

    return execute_discovery(
        provider,
        max_sources,
        session_id,
    )


@app.post("/api/sources/discover")
def discover_sources_endpoint(
    payload: DiscoveryRequest,
    request: Request,
    session_id: Annotated[
        str | None,
        Depends(optional_session),
    ],
):

    enforce_rate_limit(
        request,
        "discovery",
    )

    return execute_discovery(
        payload.provider,
        payload.max_sources,
        session_id,
    )


# ============================================================
# Source confirmation
# ============================================================

@app.post("/api/sources/confirm")
def confirm_sources_endpoint(
    payload: SourceConfirmationRequest,
    request: Request,
    session_id: Annotated[
        str,
        Depends(required_session),
    ],
):

    enforce_rate_limit(
        request,
        "confirmation",
    )

    validate_confirmation_access(
        session_id,
        payload.acknowledge_external_processing,
    )

    provider = normalize_provider_or_error(
        payload.provider
    )

    urls = list(
        dict.fromkeys(
            normalize_source_url(url)
            for url in payload.urls
        )
    )

    # File 1 performs URL validation,
    # public DNS checks and exact URL approval.

    with research_capacity():

        result = confirm_sources(
            provider,
            urls,
            session_id,
            ttl_days=payload.ttl_days,
            require_active_session=True,
        )

    final_session_check(session_id)

    return {
        "provider": provider,

        "confirmation_scope": "session",

        "official_verification": False,

        "result": safe_payload(
            result,
            session_id,
        ),

        "next_action": "retry_research",
    }


# ============================================================
# Source rejection
# ============================================================

@app.post("/api/sources/reject")
def reject_source_endpoint(
    payload: SourceDecisionRequest,
    request: Request,
    session_id: Annotated[
        str,
        Depends(required_session),
    ],
):

    enforce_rate_limit(
        request,
        "confirmation",
    )

    provider = normalize_provider_or_error(
        payload.provider
    )

    url = normalize_source_url(
        payload.url
    )

    final_session_check(session_id)

    result = reject_source(
        provider,
        url,
        session_id,
        title=payload.title,
        require_active_session=True,
    )

    # Remove cached private evidence associated
    # with the rejected source.

    delete_session_document_chunks(
        provider,
        session_id,
        source_url=url,
    )

    final_session_check(session_id)

    return {
        "status": "rejected",
        "provider": provider,
        "source": safe_payload(
            result,
            session_id,
        ),
    }


# ============================================================
# Approved source listing
# ============================================================

@app.get("/api/sources/approved/{provider}")
def approved_sources_endpoint(
    provider: str,
    session_id: Annotated[
        str,
        Depends(required_session),
    ],
    include_rejected: bool = False,
    include_expired: bool = False,
):

    provider = normalize_provider_or_error(
        provider
    )

    sources = list_session_sources(
        provider,
        session_id,
        include_rejected=include_rejected,
        include_expired=include_expired,
    )

    final_session_check(session_id)

    return {
        "provider": provider,
        "scope": "session",
        "total": len(sources),
        "sources": safe_payload(
            sources,
            session_id,
        ),
    }


# ============================================================
# Source revocation
# ============================================================

@app.post("/api/sources/revoke")
def revoke_source_endpoint(
    payload: SourceDecisionRequest,
    request: Request,
    session_id: Annotated[
        str,
        Depends(required_session),
    ],
):

    enforce_rate_limit(
        request,
        "confirmation",
    )

    provider = normalize_provider_or_error(
        payload.provider
    )

    url = normalize_source_url(
        payload.url
    )

    final_session_check(session_id)

    result = revoke_source(
        provider,
        url,
        session_id,
    )

    deleted = delete_session_document_chunks(
        provider,
        session_id,
        source_url=url,
    )

    final_session_check(session_id)

    return {
        "provider": provider,
        "source_url": url,
        "result": safe_payload(
            result,
            session_id,
        ),
        "deleted_evidence": safe_payload(
            deleted,
            session_id,
        ),
    }


# ============================================================
# Research endpoints
# ============================================================

@app.post("/api/research")
def research_endpoint(
    payload: AgentResearchRequest,
    request: Request,
    session_id: Annotated[
        str | None,
        Depends(optional_session),
    ],
):

    """
    Backward-compatible endpoint.

    Returns the original research report rather
    than the integration response wrapper.
    """

    enforce_rate_limit(
        request,
        "research",
    )

    validate_research_access(
        session_id,
        payload.acknowledge_external_processing,
    )

    with research_capacity():

        report = run_research(
            provider=payload.provider,

            question=payload.question,

            force_refresh=payload.force_refresh,

            session_id=session_id,

            publication_safe=False,

            max_recovery_attempts=(
                payload.max_recovery_attempts
            ),
        )

    final_session_check(session_id)

    return safe_payload(
        report,
        session_id,
    )


@app.post("/api/integrations/research")
def integration_research_endpoint(
    payload: AgentResearchRequest,
    request: Request,
    session_id: Annotated[
        str | None,
        Depends(optional_session),
    ],
):

    """
    Main Phase 5B integration endpoint.

    Returns:
        report
        assessment
        source confirmation
        evidence trust
        cache information
        warnings
    """

    enforce_rate_limit(
        request,
        "research",
    )

    validate_research_access(
        session_id,
        payload.acknowledge_external_processing,
    )

    with research_capacity():

        result = research_integration(
            provider=payload.provider,

            question=payload.question,

            force_refresh=payload.force_refresh,

            prefer_cache=payload.prefer_cache,

            session_id=session_id,

            publication_safe=False,

            allow_stale=payload.allow_stale,

            max_recovery_attempts=(
                payload.max_recovery_attempts
            ),
        )

    final_session_check(session_id)

    return safe_payload(
        result,
        session_id,
    )


# ============================================================
# Publication-safe guide access
# ============================================================

def load_public_guide(provider):

    identity = get_provider_identity(
        provider
    )

    if not identity["registered"]:

        raise HTTPException(
            status_code=404,
            detail="Prebuilt guide not found",
        )

    cached, diagnostics = (
        load_eligible_cached_guide(
            identity,
            allow_stale=True,
        )
    )

    if cached is None:

        raise HTTPException(
            status_code=404,
            detail=(
                "Publication-safe guide unavailable"
            ),
        )

    # File 11 validates publication policy again
    # before building the public response.

    return build_cached_response(
        identity,
        cached,
        diagnostics,
    )


def get_safe_guide_catalog():

    catalog = []

    for provider in list_prebuilt_providers():

        if isinstance(provider, dict):

            name = (
                provider.get("slug")
                or provider.get("name")
            )

        elif isinstance(provider, str):

            name = provider

        else:

            continue

        if not name:

            continue

        try:

            identity = get_provider_identity(
                name
            )

            cached, diagnostics = (
                load_eligible_cached_guide(
                    identity,
                    allow_stale=True,
                )
            )

            if cached is None:

                continue

            metadata = cached["metadata"]

            freshness = cached["freshness"]

            report = cached["report"]

            supported_claims = sum(
                claim.get("status") == "SUPPORTED"
                for claim in report.get("claims", [])
            )

            catalog.append({
                **metadata,

                "provider": identity["provider"],

                "slug": identity["slug"],

                "display_name": (
                    identity["display_name"]
                ),

                "category": identity["category"],

                "origin": "prebuilt",

                "available": True,

                "publication_safe": True,

                "freshness": freshness,

                "statistics": {
                    "total_claims": len(
                        report.get("claims", [])
                    ),

                    "supported_claims": (
                        supported_claims
                    ),

                    "total_sources": len(
                        report.get("sources", [])
                    ),
                },
            })

        except (
            ResearchServiceError,
            GuideServiceError,
            ValueError,
            KeyError,
        ):

            # Fail closed for individual invalid guides.

            continue

    return safe_payload(catalog)


@app.get("/api/guides")
def list_guides_endpoint(
    search: str = Query(
        default="",
        max_length=100,
    ),
    category: str | None = Query(
        default=None,
        max_length=100,
    ),
):

    catalog = get_safe_guide_catalog()

    query = search.strip().casefold()

    if query:

        catalog = [
            guide
            for guide in catalog

            if query in str(
                guide.get("display_name", "")
            ).casefold()

            or query in str(
                guide.get("provider", "")
            ).casefold()
        ]

    if category:

        catalog = [
            guide
            for guide in catalog

            if str(
                guide.get("category", "")
            ).casefold()
            == category.casefold()
        ]

    return catalog


@app.get("/api/guides/statistics")
def guide_statistics_endpoint():

    catalog = get_safe_guide_catalog()

    registered = len(
        list_prebuilt_providers()
    )

    fresh = sum(
        guide.get(
            "freshness", {}
        ).get("is_fresh") is True

        for guide in catalog
    )

    available = len(catalog)

    return {
        "registered_providers": registered,

        "available_guides": available,

        "total_guides": available,

        "fresh_guides": fresh,

        "stale_guides": available - fresh,

        "missing_guides": max(
            0,
            registered - available,
        ),

        "publication_safe_guides": available,

        "coverage_percentage": (
            round(
                available / registered * 100,
                2,
            )
            if registered
            else 0
        ),
    }


@app.get("/api/guides/{provider}/metadata")
def guide_metadata_endpoint(
    provider: str,
):

    result = load_public_guide(
        provider
    )

    return {
        "provider": result["provider"],

        "origin": "prebuilt",

        "metadata": result["metadata"],

        "freshness": result["freshness"],

        "evidence_trust": result[
            "evidence_trust"
        ],
    }


@app.get("/api/guides/{provider}")
def guide_details_endpoint(
    provider: str,
):

    result = load_public_guide(
        provider
    )

    # Preserve the integration wrapper and provide
    # a nested guide object for older callers.

    return {
        **result,

        "guide": {
            "metadata": result["metadata"],
            "report": result["report"],
            "assessment": result["assessment"],
        },
    }


# ============================================================
# Existing RAG endpoints
# ============================================================

@app.post("/api/rag/ingest")
def ingest_endpoint(
    payload: IngestionRequest,
    request: Request,
):

    require_admin(request)

    provider = normalize_provider_or_error(
        payload.provider
    )

    with research_capacity():

        result = ingest_provider(
            provider,

            session_id=None,

            force_refresh=payload.force_refresh,
        )

    return safe_payload(result)


@app.post("/api/rag/retrieve")
def retrieve_endpoint(
    payload: RetrievalRequest,
    request: Request,
    session_id: Annotated[
        str | None,
        Depends(optional_session),
    ],
):

    enforce_rate_limit(
        request,
        "retrieval",
    )

    provider = normalize_provider_or_error(
        payload.provider
    )

    # This legacy endpoint remains official-only.
    # Private retrieval goes through the complete
    # authorized research workflow.

    with research_capacity():

        results = retrieve_documents(
            provider,

            payload.question,

            top_k=payload.top_k,

            session_id=None,

            publication_safe=True,
        )

    for source in results:

        if (
            source.get("trust_status") != "official"
            or source.get("storage_scope") != "shared"
        ):

            raise ResearchAuthorizationError(
                "Non-public evidence in legacy retrieval"
            )

        decision = classify_source(
            provider,
            source["source_url"],
            session_id=session_id,
            resolve_dns=False,
        )

        if decision.get("trust_status") != "official":

            raise ResearchAuthorizationError(
                "Source is no longer authorized"
            )

    final_session_check(session_id)

    return {
        "provider": provider,
        "question": payload.question,
        "results": safe_payload(results),
        "total_results": len(results),
        "publication_safe": True,
    }


@app.post("/api/rag/ask")
def rag_ask_endpoint(
    payload: ResearchRequest,
    request: Request,
):

    enforce_rate_limit(
        request,
        "research",
    )

    validate_research_access(None)

    # Route legacy RAG answers through the verified
    # workflow instead of the old unverified generator.

    with research_capacity():

        report = run_research(
            provider=payload.provider,

            question=payload.question,

            session_id=None,

            publication_safe=True,

            max_recovery_attempts=0,
        )

    supported_claims = [
        claim
        for claim in report.get("claims", [])
        if claim.get("status") == "SUPPORTED"
    ]

    answer = "\n\n".join(
        claim["statement"]
        for claim in supported_claims
    )

    if not answer:

        answer = (
            "Insufficient verified documentation "
            "to answer the question."
        )

    return {
        "provider": report["provider"],

        "question": payload.question,

        "status": report["status"],

        "answer": answer,

        "sources": report.get("sources", []),

        "report": report,
    }


# ============================================================
# Administrative LLM test
# ============================================================

@app.post("/api/test-llm")
def test_llm_endpoint(
    request: Request,
):

    require_admin(request)

    if not NVIDIA_API_KEY:

        raise HTTPException(
            status_code=503,
            detail="Inference provider not configured",
        )

    try:

        with research_capacity():

            result = ask_nemotron(
                "Explain OAuth in one short sentence.",
                max_tokens=256,
            )

    except Exception:

        raise HTTPException(
            status_code=502,
            detail="Inference provider unavailable",
        ) from None

    return {
        "status": "success",
        "model_response": result,
    }
