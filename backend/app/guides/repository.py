
import json
import os
import tempfile

from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from pydantic import ValidationError

from app.quality.schemas import PrebuiltGuide

from app.guides.registry import (
    GUIDE_SCHEMA_VERSION,
    REGISTRY_VERSION,
    resolve_provider_slug,
    get_provider_config,
    get_provider_summary,
    list_registered_providers,
)


# ==========================================
# STORAGE CONFIGURATION
# ==========================================

BACKEND_DIR = Path(__file__).resolve().parents[2]

PROJECT_DIR = BACKEND_DIR.parent

GUIDES_DIR = PROJECT_DIR / "data" / "guides"

DEFAULT_MAX_AGE_DAYS = 30

MAX_GUIDE_SIZE_BYTES = 10 * 1024 * 1024

WRITE_LOCK = RLock()


# ==========================================
# CUSTOM EXCEPTIONS
# ==========================================

class GuideRepositoryError(Exception):
    """Base exception for repository errors."""


class UnknownProviderError(GuideRepositoryError):
    """Provider is not registered."""


class GuideNotFoundError(GuideRepositoryError):
    """No stored guide exists for the provider."""


class InvalidGuideError(GuideRepositoryError):
    """Guide content or metadata is invalid."""


class GuideStorageError(GuideRepositoryError):
    """Guide could not be read or written."""


class GuideVersionError(InvalidGuideError):
    """Stored guide uses an unsupported schema."""


# ==========================================
# DATETIME UTILITIES
# ==========================================

def utc_now() -> datetime:

    return datetime.now(timezone.utc)


def utc_now_iso() -> str:

    return utc_now().isoformat()


def parse_datetime(value: str) -> datetime:
    """
    Parse an ISO-8601 timestamp.

    Timezone information is required.
    """

    if not isinstance(value, str) or not value.strip():

        raise InvalidGuideError(
            "Guide timestamp is missing or invalid."
        )

    try:

        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

    except ValueError as exc:

        raise InvalidGuideError(
            "Guide timestamp is not valid ISO-8601."
        ) from exc

    if parsed.tzinfo is None:

        raise InvalidGuideError(
            "Guide timestamp must include a timezone."
        )

    return parsed.astimezone(
        timezone.utc
    )


# ==========================================
# GUIDE DIRECTORY INITIALIZATION
# ==========================================

def initialize_repository() -> Path:

    try:

        GUIDES_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )

        if GUIDES_DIR.is_symlink():

            raise GuideStorageError(
                "Guide directory must not be a symbolic link."
            )

        return GUIDES_DIR.resolve()

    except OSError as exc:

        raise GuideStorageError(
            "Unable to initialize guide storage."
        ) from exc


# ==========================================
# SAFE PROVIDER IDENTIFIERS
# ==========================================

def require_provider_slug(
    provider_name: str,
) -> str:

    slug = resolve_provider_slug(
        provider_name
    )

    if slug is None:

        raise UnknownProviderError(
            f"Provider is not registered: {provider_name}"
        )

    return slug


# ==========================================
# SAFE FILE PATH RESOLUTION
# ==========================================

def get_guide_path(
    provider_name: str,
) -> Path:
    """
    Resolve a guide path using a registered slug.

    User input is never directly used as a filename.
    """

    slug = require_provider_slug(
        provider_name
    )

    directory = initialize_repository()

    path = directory / f"{slug}.json"

    if path.is_symlink():

        raise GuideStorageError(
            "Symbolic-link guide files are not allowed."
        )

    resolved_path = path.resolve()

    if resolved_path.parent != directory:

        raise GuideStorageError(
            "Guide path is outside the storage directory."
        )

    return resolved_path


# ==========================================
# GUIDE VALIDATION
# ==========================================

def validate_guide(
    guide: PrebuiltGuide | dict,
    expected_provider: str | None = None,
) -> PrebuiltGuide:
    """
    Validate the guide schema and ensure that
    metadata, report and assessment refer
    to the same registered provider.
    """

    try:

        payload = (
            guide.model_dump(mode="json")
            if isinstance(guide, PrebuiltGuide)
            else guide
        )

        validated = PrebuiltGuide.model_validate(
            payload
        )

    except (
        ValidationError,
        TypeError,
        ValueError,
    ) as exc:

        raise InvalidGuideError(
            "Guide does not match the PrebuiltGuide schema."
        ) from exc

    metadata = validated.metadata

    slug = resolve_provider_slug(
        metadata.provider
    )

    if slug is None:

        raise InvalidGuideError(
            "Guide metadata contains an unknown provider."
        )

    if expected_provider is not None:

        expected_slug = require_provider_slug(
            expected_provider
        )

        if slug != expected_slug:

            raise InvalidGuideError(
                "Guide provider does not match the requested provider."
            )

    if metadata.schema_version != GUIDE_SCHEMA_VERSION:

        raise GuideVersionError(
            "Unsupported guide schema version: "
            f"{metadata.schema_version}"
        )

    config = get_provider_config(
        slug
    )

    if metadata.display_name != config["name"]:

        raise InvalidGuideError(
            "Guide display name does not match the registry."
        )

    if metadata.category != config["category"]:

        raise InvalidGuideError(
            "Guide category does not match the registry."
        )

    if metadata.origin != "prebuilt":

        raise InvalidGuideError(
            "Only prebuilt guides may be stored in this repository."
        )

    generated_at = parse_datetime(
        metadata.generated_at
    )

    if generated_at > utc_now():

        raise InvalidGuideError(
            "Guide generation timestamp is in the future."
        )

    if metadata.last_reviewed_at:

        reviewed_at = parse_datetime(
            metadata.last_reviewed_at
        )

        if reviewed_at < generated_at:

            raise InvalidGuideError(
                "Review timestamp precedes guide generation."
            )

        if reviewed_at > utc_now():

            raise InvalidGuideError(
                "Review timestamp is in the future."
            )

    report = validated.report

    if not isinstance(report, dict):

        raise InvalidGuideError(
            "Guide research report must be an object."
        )

    report_provider = resolve_provider_slug(
        report.get("provider", "")
    )

    if report_provider != slug:

        raise InvalidGuideError(
            "Research report provider does not match guide metadata."
        )

    assessment_provider = resolve_provider_slug(
        validated.assessment.provider
    )

    if assessment_provider != slug:

        raise InvalidGuideError(
            "Quality assessment provider does not match guide metadata."
        )

    # Only successful or partial research reports
    # are eligible for prebuilt guide storage.

    if report.get("status") not in (
        "completed",
        "partial",
    ):

        raise InvalidGuideError(
            "Failed or insufficient-evidence reports "
            "cannot be published as prebuilt guides."
        )

    claims = report.get("claims")

    sources = report.get("sources")

    if not isinstance(claims, list) or not claims:

        raise InvalidGuideError(
            "Guide must contain research claims."
        )

    if not isinstance(sources, list) or not sources:

        raise InvalidGuideError(
            "Guide must contain documentation sources."
        )

    if not all(
        isinstance(claim, dict)
        for claim in claims
    ):

        raise InvalidGuideError(
            "Research claims must be objects."
        )

    if not all(
        isinstance(source, dict)
        for source in sources
    ):

        raise InvalidGuideError(
            "Documentation sources must be objects."
        )

    supported_claims = [

        claim

        for claim in claims

        if claim.get("status") == "SUPPORTED"
    ]

    if not supported_claims:

        raise InvalidGuideError(
            "Guide must contain at least one supported claim."
        )

    return validated


# ==========================================
# GUIDE STATISTICS
# ==========================================

def get_guide_statistics(
    guide: PrebuiltGuide,
) -> dict:

    report = guide.report

    claims = report.get("claims", [])

    sources = report.get("sources", [])

    counts = {
        "SUPPORTED": 0,
        "PARTIALLY_SUPPORTED": 0,
        "UNVERIFIED": 0,
        "CONTRADICTED": 0,
        "UNKNOWN": 0,
    }

    for claim in claims:

        status = claim.get(
            "status",
            "UNKNOWN",
        )

        if status not in counts:

            status = "UNKNOWN"

        counts[status] += 1

    unique_source_urls = {

        source.get("source_url")

        for source in sources

        if source.get("source_url")
    }

    total_claims = len(claims)

    supported = counts["SUPPORTED"]

    support_rate = (

        round(
            supported / total_claims * 100,
            1,
        )

        if total_claims
        else None
    )

    return {
        "total_claims": total_claims,

        "supported_claims": supported,

        "partially_supported_claims": (
            counts["PARTIALLY_SUPPORTED"]
        ),

        "unverified_claims": counts["UNVERIFIED"],

        "contradicted_claims": counts["CONTRADICTED"],

        "unknown_claims": counts["UNKNOWN"],

        "support_rate": support_rate,

        "evidence_chunk_count": len(sources),

        "unique_source_count": len(unique_source_urls),

        "support_rate_is_accuracy": False,
    }


# ==========================================
# CACHE FRESHNESS
# ==========================================

def get_cache_freshness(
    guide: PrebuiltGuide,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
) -> dict:
    """
    Determine freshness using the original
    generation timestamp.

    Manual review does not automatically
    reset documentation freshness.
    """

    if not 0 <= max_age_days < float("inf"):

        raise ValueError(
            "max_age_days must be finite and non-negative."
        )

    generated_at = parse_datetime(
        guide.metadata.generated_at
    )

    checked_at = utc_now()

    age_seconds = (
        checked_at - generated_at
    ).total_seconds()

    if age_seconds < 0:

        raise InvalidGuideError(
            "Guide generation timestamp is in the future."
        )

    age_days = age_seconds / 86400

    is_stale = age_days >= max_age_days

    return {
        "status": (
            "stale"
            if is_stale
            else "fresh"
        ),

        "is_fresh": not is_stale,

        "is_stale": is_stale,

        "refresh_recommended": is_stale,

        "age_days": round(age_days, 4),

        "max_age_days": max_age_days,

        "generated_at": generated_at.isoformat(),

        "last_reviewed_at": (
            guide.metadata.last_reviewed_at
        ),

        "checked_at": checked_at.isoformat(),

        "basis": "guide_generation_timestamp",

        "description": (

            "Guide exceeds the configured cache age. "
            "Refresh is recommended."

            if is_stale

            else

            "Guide is within the configured cache age."
        ),
    }


# ==========================================
# ATOMIC JSON WRITES
# ==========================================

def atomic_write_json(
    path: Path,
    payload: dict,
) -> None:
    """
    Write to a temporary file in the same
    directory, then atomically replace
    the destination file.

    If writing fails before replacement,
    the previous guide remains unchanged.
    """

    temp_path = None

    try:

        serialized = json.dumps(
            payload,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        ) + "\n"

        encoded = serialized.encode(
            "utf-8"
        )

        if len(encoded) > MAX_GUIDE_SIZE_BYTES:

            raise InvalidGuideError(
                "Guide exceeds the maximum permitted file size."
            )

        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{path.stem}-",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temp_file:

            temp_path = Path(
                temp_file.name
            )

            temp_file.write(
                encoded
            )

            temp_file.flush()

            os.fsync(
                temp_file.fileno()
            )

        # Closing the temporary file before
        # os.replace is important on Windows.

        os.replace(
            temp_path,
            path,
        )

        temp_path = None

    except OSError as exc:

        raise GuideStorageError(
            "Unable to write guide file."
        ) from exc

    except (
        TypeError,
        ValueError,
    ) as exc:

        raise InvalidGuideError(
            "Guide could not be serialized as valid JSON."
        ) from exc

    finally:

        if temp_path is not None:

            try:

                temp_path.unlink(
                    missing_ok=True
                )

            except OSError:

                # Best-effort cleanup.
                pass


# ==========================================
# SAVE GUIDE
# ==========================================

def save_guide(
    guide: PrebuiltGuide | dict,
    overwrite: bool = True,
) -> dict:
    """
    Validate and persist a complete guide.

    The caller must explicitly supply the
    generated guide and quality assessment.
    """

    validated = validate_guide(
        guide
    )

    slug = require_provider_slug(
        validated.metadata.provider
    )

    with WRITE_LOCK:

        path = get_guide_path(
            slug
        )

        existed = path.exists()

        if existed and not overwrite:

            raise GuideStorageError(
                f"A guide already exists for {slug}."
            )

        atomic_write_json(
            path,
            validated.model_dump(
                mode="json"
            ),
        )

    return {
        "provider": slug,

        "status": (
            "updated"
            if existed
            else "created"
        ),

        "filename": path.name,

        "schema_version": GUIDE_SCHEMA_VERSION,

        "saved_at": utc_now_iso(),

        "generated_at": (
            validated.metadata.generated_at
        ),

        "review_status": (
            validated.metadata.review_status
        ),

        "statistics": get_guide_statistics(
            validated
        ),
    }


# ==========================================
# READ GUIDE
# ==========================================

def load_guide(
    provider_name: str,
) -> PrebuiltGuide:
    """
    Retrieve and validate a stored guide.

    Invalid JSON, schema mismatches and
    unsupported versions are reported
    explicitly rather than silently ignored.
    """

    path = get_guide_path(
        provider_name
    )

    try:

        with path.open("rb") as file:

            content = file.read(
                MAX_GUIDE_SIZE_BYTES + 1
            )

        if len(content) > MAX_GUIDE_SIZE_BYTES:

            raise InvalidGuideError(
                "Stored guide exceeds the maximum file size."
            )

        payload = json.loads(
            content.decode("utf-8")
        )

    except FileNotFoundError as exc:

        raise GuideNotFoundError(
            f"No stored guide exists for {provider_name}."
        ) from exc

    except (
        json.JSONDecodeError,
        UnicodeDecodeError,
    ) as exc:

        raise InvalidGuideError(
            "Stored guide contains invalid JSON."
        ) from exc

    except OSError as exc:

        raise GuideStorageError(
            "Unable to read stored guide."
        ) from exc

    return validate_guide(
        payload,
        expected_provider=provider_name,
    )


# ==========================================
# OPTIONAL GUIDE RETRIEVAL
# ==========================================

def try_load_guide(
    provider_name: str,
) -> PrebuiltGuide | None:
    """
    Return None only for a missing guide.

    Corruption and validation errors are
    deliberately not suppressed.
    """

    try:

        return load_guide(
            provider_name
        )

    except GuideNotFoundError:

        return None


# ==========================================
# GUIDE EXISTENCE
# ==========================================

def guide_exists(
    provider_name: str,
) -> bool:
    """
    Check whether a guide file exists.

    Existence does not guarantee that
    the guide is valid or fresh.
    """

    try:

        return get_guide_path(
            provider_name
        ).is_file()

    except UnknownProviderError:

        return False


# ==========================================
# GUIDE METADATA
# ==========================================

def get_guide_metadata(
    provider_name: str,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
) -> dict:
    """
    Return provider metadata and the
    actual state of its stored guide.
    """

    slug = require_provider_slug(
        provider_name
    )

    summary = get_provider_summary(
        slug
    )

    result = {
        **summary,

        "guide_available": False,

        "guide_status": "missing",

        "metadata": None,

        "freshness": None,

        "statistics": None,

        "difficulty": None,

        "research_status": None,

        "error": None,
    }

    try:

        guide = load_guide(
            slug
        )

        freshness = get_cache_freshness(
            guide,
            max_age_days,
        )

        result.update({
            "guide_available": True,

            "guide_status": freshness["status"],

            "metadata": guide.metadata.model_dump(
                mode="json"
            ),

            "freshness": freshness,

            "statistics": get_guide_statistics(
                guide
            ),

            "difficulty": guide.assessment.difficulty.model_dump(
                mode="json"
            ),

            "research_status": guide.report.get(
                "status"
            ),
        })

    except GuideNotFoundError:

        pass

    except GuideVersionError as exc:

        result.update({
            "guide_status": "incompatible",
            "error": str(exc),
        })

    except InvalidGuideError as exc:

        result.update({
            "guide_status": "invalid",
            "error": str(exc),
        })

    except GuideStorageError:

        result.update({
            "guide_status": "storage_error",
            "error": "Unable to access guide storage.",
        })

    return result


# ==========================================
# RETRIEVE COMPLETE GUIDE
# ==========================================

def get_guide(
    provider_name: str,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
) -> dict:
    """
    Return the stored guide with cache
    freshness and computed statistics.

    Stale guides remain accessible.
    No automatic regeneration occurs here.
    """

    slug = require_provider_slug(
        provider_name
    )

    guide = load_guide(
        slug
    )

    return {
        "provider": slug,

        "origin": "prebuilt",

        "cache_hit": True,

        "freshness": get_cache_freshness(
            guide,
            max_age_days,
        ),

        "statistics": get_guide_statistics(
            guide
        ),

        "guide": guide.model_dump(
            mode="json"
        ),
    }


# ==========================================
# LIST GUIDES
# ==========================================

def list_guides(
    available_only: bool = False,
    category: str | None = None,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
) -> list[dict]:
    """
    List registered providers together with
    their actual guide availability.
    """

    results = []

    providers = list_registered_providers()

    for provider in providers:

        if category:

            if (
                provider["category"].strip().casefold()
                != category.strip().casefold()
            ):

                continue

        metadata = get_guide_metadata(
            provider["slug"],
            max_age_days,
        )

        if (
            available_only
            and not metadata["guide_available"]
        ):

            continue

        results.append(
            metadata
        )

    return results


# ==========================================
# SEARCH STORED GUIDES
# ==========================================

def search_guides(
    query: str = "",
    available_only: bool = False,
    category: str | None = None,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
) -> list[dict]:

    from app.guides.registry import (
        search_registered_providers,
    )

    providers = search_registered_providers(
        query=query,
        category=category,
    )

    results = []

    for provider in providers:

        metadata = get_guide_metadata(
            provider["slug"],
            max_age_days,
        )

        if (
            available_only
            and not metadata["guide_available"]
        ):

            continue

        results.append(
            metadata
        )

    return results


# ==========================================
# DELETE GUIDE
# ==========================================

def delete_guide(
    provider_name: str,
) -> bool:
    """
    Delete a stored guide.

    Returns False if the guide does not exist.

    This is an administrative operation.
    Do not expose it as an unauthenticated API.
    """

    with WRITE_LOCK:

        path = get_guide_path(
            provider_name
        )

        try:

            path.unlink()

            return True

        except FileNotFoundError:

            return False

        except OSError as exc:

            raise GuideStorageError(
                "Unable to delete stored guide."
            ) from exc


# ==========================================
# REPOSITORY STATISTICS
# ==========================================

def get_repository_statistics(
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
) -> dict:

    guides = list_guides(
        max_age_days=max_age_days
    )

    statuses = {
        "fresh": 0,
        "stale": 0,
        "missing": 0,
        "invalid": 0,
        "incompatible": 0,
        "storage_error": 0,
    }

    total_claims = 0

    total_supported_claims = 0

    for item in guides:

        status = item["guide_status"]

        statuses[status] = (
            statuses.get(status, 0) + 1
        )

        statistics = item.get(
            "statistics"
        )

        if statistics:

            total_claims += statistics[
                "total_claims"
            ]

            total_supported_claims += statistics[
                "supported_claims"
            ]

    available = (
        statuses["fresh"]
        + statuses["stale"]
    )

    total_providers = len(guides)

    coverage = (

        round(
            available / total_providers * 100,
            1,
        )

        if total_providers
        else 0
    )

    return {
        "registry_version": REGISTRY_VERSION,

        "guide_schema_version": GUIDE_SCHEMA_VERSION,

        "registered_providers": total_providers,

        "available_guides": available,

        "fresh_guides": statuses["fresh"],

        "stale_guides": statuses["stale"],

        "missing_guides": statuses["missing"],

        "invalid_guides": statuses["invalid"],

        "incompatible_guides": statuses["incompatible"],

        "storage_errors": statuses["storage_error"],

        "library_coverage_percent": coverage,

        "total_claims": total_claims,

        "total_supported_claims": total_supported_claims,

        "max_age_days": max_age_days,

        "checked_at": utc_now_iso(),
    }


# ==========================================
# REPOSITORY HEALTH
# ==========================================

def check_repository_health() -> dict:
    """
    Check repository accessibility and
    report guide-level storage problems.

    Does not call the research model.
    """

    try:

        directory = initialize_repository()

        readable = os.access(
            directory,
            os.R_OK,
        )

        writable = os.access(
            directory,
            os.W_OK,
        )

        statistics = get_repository_statistics()

        problems = (
            statistics["invalid_guides"]
            + statistics["incompatible_guides"]
            + statistics["storage_errors"]
        )

        if not readable:

            status = "unhealthy"

        elif not writable or problems:

            status = "degraded"

        else:

            status = "healthy"

        return {
            "status": status,

            "storage_type": "local_json",

            "readable": readable,

            "writable": writable,

            "statistics": statistics,

            "checked_at": utc_now_iso(),
        }

    except GuideRepositoryError:

        return {
            "status": "unhealthy",

            "storage_type": "local_json",

            "error": "Guide repository is unavailable.",

            "checked_at": utc_now_iso(),
        }


# ==========================================
# COMMAND-LINE INTERFACE
# ==========================================

def main() -> None:

    import argparse

    parser = argparse.ArgumentParser(
        description="APM Integrations guide repository"
    )

    parser.add_argument(
        "command",

        nargs="?",

        default="status",

        choices=[
            "status",
            "list",
            "show",
            "metadata",
            "health",
        ],
    )

    parser.add_argument(
        "provider",
        nargs="?",
    )

    parser.add_argument(
        "--available-only",
        action="store_true",
    )

    parser.add_argument(
        "--max-age-days",
        type=float,
        default=DEFAULT_MAX_AGE_DAYS,
    )

    args = parser.parse_args()

    try:

        if args.command == "status":

            result = get_repository_statistics(
                args.max_age_days
            )

        elif args.command == "list":

            result = list_guides(
                available_only=args.available_only,
                max_age_days=args.max_age_days,
            )

        elif args.command == "health":

            result = check_repository_health()

        elif args.command in (
            "show",
            "metadata",
        ):

            if not args.provider:

                parser.error(
                    "A provider name is required."
                )

            if args.command == "show":

                result = get_guide(
                    args.provider,
                    args.max_age_days,
                )

            else:

                result = get_guide_metadata(
                    args.provider,
                    args.max_age_days,
                )

        print(
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
            )
        )

    except (
        GuideRepositoryError,
        ValueError,
    ) as exc:

        parser.exit(
            1,
            f"Repository error: {exc}\n",
        )


if __name__ == "__main__":

    main()
