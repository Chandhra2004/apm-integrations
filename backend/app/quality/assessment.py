
from datetime import datetime, timezone
from app.quality.schemas import IntegrationAssessment
from app.quality.schemas import (
    AssessmentEvidence,
    DifficultyFactor,
    DifficultyAssessment,
    TimeEstimate,
    EngineeringTask,
    EngineeringEffort,
    AgentCapability,
    AgentAssessment,
)

from app.agents.verification_agent import (
    validate_claim_evidence,
)


# ==========================================
# CONFIGURATION
# ==========================================

RUBRIC_VERSION = "1.0"

MAX_DIFFICULTY_SCORE = 18

ESTIMATE_ASSUMPTIONS = [
    "One developer familiar with OAuth 2.0.",
    "An existing backend application is available.",
    "A provider account and test environment are available.",
    "The target integration uses a supported OAuth flow.",
    "The developer has permission to configure the application.",
]

ESTIMATE_EXCLUSIONS = [
    "Provider application verification waiting time.",
    "Marketplace review waiting time.",
    "Administrator approval waiting time.",
    "Legal and compliance reviews.",
    "Production infrastructure provisioning.",
    "Provider-specific API business logic.",
    "Unexpected debugging or account restrictions.",
]


# ==========================================
# GENERAL UTILITIES
# ==========================================

def utc_now() -> str:

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize(value: str) -> str:

    return str(value or "").strip().lower()


def contains_any(
    text: str,
    terms: list[str],
) -> bool:

    text = normalize(text)

    return any(
        normalize(term) in text
        for term in terms
    )


# ==========================================
# EVIDENCE UTILITIES
# ==========================================

def get_source_map(report: dict) -> dict:

    return {
        source["source_id"]: source

        for source in report.get("sources", [])

        if isinstance(source, dict)
        and source.get("source_id")
    }


def get_supported_claims(
    report: dict,
    categories: list[str] | None = None,
) -> list[dict]:
    """
    Only use claims classified as SUPPORTED.

    Revalidate their source references and
    quotations before using them in an assessment.
    """

    source_map = get_source_map(report)

    supported = []

    for claim in report.get("claims", []):

        if claim.get("status") != "SUPPORTED":
            continue

        if (
            categories is not None
            and claim.get("category")
            not in categories
        ):
            continue

        try:

            valid, _ = validate_claim_evidence(
                claim,
                source_map,
            )

        except (
            KeyError,
            TypeError,
            ValueError,
        ):

            valid = False

        if valid:

            supported.append(claim)

    return supported


def collect_evidence(
    claims: list[dict],
    report: dict,
) -> list[AssessmentEvidence]:

    source_map = get_source_map(report)

    evidence = []

    seen = set()

    for claim in claims:

        for reference in claim.get(
            "evidence",
            [],
        ):

            source_id = reference.get(
                "source_id"
            )

            source = source_map.get(
                source_id
            )

            quote = str(
                reference.get("quote", "")
            ).strip()

            if not source or not quote:
                continue

            source_url = source.get(
                "source_url"
            )

            if not source_url:
                continue

            key = (
                source_id,
                quote,
            )

            if key in seen:
                continue

            seen.add(key)

            evidence.append(
                AssessmentEvidence(
                    source_id=source_id,
                    source_url=source_url,
                    quote=quote,
                )
            )

    return evidence


def find_matching_claims(
    claims: list[dict],
    terms: list[str],
) -> list[dict]:

    return [
        claim

        for claim in claims

        if contains_any(
            claim.get("statement", ""),
            terms,
        )
    ]


def create_unknown_factor(
    name: str,
    reason: str,
) -> DifficultyFactor:

    return DifficultyFactor(
        name=name,
        score=None,
        reason=reason,
        confidence="Unknown",
        evidence=[],
    )


def create_factor(
    name: str,
    score: int,
    reason: str,
    claims: list[dict],
    report: dict,
) -> DifficultyFactor:

    evidence = collect_evidence(
        claims,
        report,
    )

    if not evidence:

        return create_unknown_factor(
            name,
            "No valid evidence was available "
            "for this factor.",
        )

    return DifficultyFactor(
        name=name,
        score=score,
        reason=reason,
        confidence="Low",
        evidence=evidence,
    )


# ==========================================
# FACTOR 1: APPLICATION REGISTRATION
# ==========================================

def assess_registration(
    report: dict,
) -> DifficultyFactor:

    name = "Application registration"

    claims = get_supported_claims(
        report,
        ["app_registration"],
    )

    if not claims:

        return create_unknown_factor(
            name,
            "Application registration requirements "
            "were not established.",
        )

    complex_claims = find_matching_claims(
        claims,
        [
            "must verify your organization",
            "requires organization verification",
            "must verify your business",
            "requires business verification",
        ],
    )

    if complex_claims:

        return create_factor(
            name,
            3,
            "Evidence indicates additional "
            "organization or business verification.",
            complex_claims,
            report,
        )

    additional_claims = find_matching_claims(
        claims,
        [
            "configure a consent screen",
            "configure the consent screen",
            "must configure",
            "required configuration",
        ],
    )

    if additional_claims:

        return create_factor(
            name,
            2,
            "Evidence indicates additional "
            "application configuration.",
            additional_claims,
            report,
        )

    standard_claims = find_matching_claims(
        claims,
        [
            "create an app",
            "create an application",
            "register an application",
            "register an app",
            "create an oauth app",
            "create an oauth application",
            "create a new app",
            "create a new application",
            "create an oauth client",
            "register an oauth client",
        ],
    )

    if standard_claims:

        return create_factor(
            name,
            1,
            "Standard application registration "
            "is documented. Additional prerequisites "
            "may still exist.",
            standard_claims,
            report,
        )

    return create_unknown_factor(
        name,
        "Registration information exists, "
        "but its complexity could not be "
        "classified reliably.",
    )


# ==========================================
# FACTOR 2: OAUTH IMPLEMENTATION
# ==========================================

def assess_oauth_flow(
    report: dict,
) -> DifficultyFactor:

    name = "OAuth implementation"

    claims = get_supported_claims(
        report,
        [
            "oauth_flow",
            "redirect_uri",
        ],
    )

    if not claims:

        return create_unknown_factor(
            name,
            "OAuth implementation details "
            "were not established.",
        )

    complex_claims = find_matching_claims(
        claims,
        [
            "requires mutual tls",
            "must use mutual tls",
            "requires signed client assertions",
            "must use private_key_jwt",
        ],
    )

    if complex_claims:

        return create_factor(
            name,
            3,
            "Evidence indicates advanced "
            "authentication requirements.",
            complex_claims,
            report,
        )

    additional_claims = find_matching_claims(
        claims,
        [
            "pkce is required",
            "requires pkce",
            "must use pkce",
            "pkce is mandatory",
            "proof key for code exchange is required",
        ],
    )

    if additional_claims:

        return create_factor(
            name,
            2,
            "Evidence indicates a required "
            "additional OAuth mechanism. "
            "Its applicability must be checked "
            "for the selected client type.",
            additional_claims,
            report,
        )

    standard_claims = find_matching_claims(
        claims,
        [
            "authorization code",
            "authorization endpoint",
            "authorization url",
            "token endpoint",
            "exchange the code",
            "exchange an authorization code",
        ],
    )

    if standard_claims:

        return create_factor(
            name,
            1,
            "Standard OAuth authorization or "
            "token exchange is documented.",
            standard_claims,
            report,
        )

    return create_unknown_factor(
        name,
        "OAuth information exists, but the "
        "implementation flow is unclear.",
    )


# ==========================================
# FACTOR 3: PERMISSION COMPLEXITY
# ==========================================

def assess_permissions(
    report: dict,
) -> DifficultyFactor:

    name = "Permission complexity"

    claims = get_supported_claims(
        report,
        ["permissions"],
    )

    if not claims:

        return create_unknown_factor(
            name,
            "Permission and scope requirements "
            "were not established.",
        )

    restricted_claims = find_matching_claims(
        claims,
        [
            "restricted scopes",
            "restricted permissions",
            "privileged permissions",
            "privileged scopes",
        ],
    )

    if restricted_claims:

        return create_factor(
            name,
            3,
            "Restricted or privileged permissions "
            "are documented. This score reflects "
            "potential complexity, not a claim that "
            "every integration requires them.",
            restricted_claims,
            report,
        )

    multiple_claims = find_matching_claims(
        claims,
        [
            "bot scopes",
            "user scopes",
            "delegated permissions",
            "application permissions",
            "granular permissions",
            "granular scopes",
        ],
    )

    if multiple_claims:

        return create_factor(
            name,
            2,
            "The provider exposes distinct or "
            "granular permission types.",
            multiple_claims,
            report,
        )

    basic_claims = find_matching_claims(
        claims,
        [
            "scope",
            "permission",
            "read access",
            "write access",
        ],
    )

    if basic_claims:

        return create_factor(
            name,
            1,
            "Scope-based or permission-based "
            "access is documented.",
            basic_claims,
            report,
        )

    return create_unknown_factor(
        name,
        "Permission complexity could not "
        "be classified reliably.",
    )


# ==========================================
# FACTOR 4: APPROVAL REQUIREMENTS
# ==========================================

def assess_approval_complexity(
    report: dict,
) -> DifficultyFactor:

    name = "Approval requirements"

    claims = get_supported_claims(
        report,
        ["approval"],
    )

    if not claims:

        return create_unknown_factor(
            name,
            "Approval requirements were "
            "not established.",
        )

    provider_claims = find_matching_claims(
        claims,
        [
            "requires provider approval",
            "must undergo verification",
            "verification is required",
            "must be reviewed",
            "requires app review",
            "must submit your app for review",
        ],
    )

    if provider_claims:

        return create_factor(
            name,
            3,
            "Evidence indicates a provider review "
            "or verification path. Applicability "
            "depends on scopes and distribution.",
            provider_claims,
            report,
        )

    admin_claims = find_matching_claims(
        claims,
        [
            "administrator approval is required",
            "admin approval is required",
            "requires admin approval",
            "requires administrator approval",
            "requires admin consent",
            "must be approved by an administrator",
        ],
    )

    if admin_claims:

        return create_factor(
            name,
            2,
            "Evidence indicates an administrator "
            "approval path for applicable scenarios.",
            admin_claims,
            report,
        )

    consent_claims = find_matching_claims(
        claims,
        [
            "user consent is required",
            "user must authorize",
            "user must grant",
            "user grants permission",
            "user approves",
            "user authorizes",
        ],
    )

    if consent_claims:

        return create_factor(
            name,
            1,
            "User authorization is documented. "
            "Other approval requirements may apply.",
            consent_claims,
            report,
        )

    return create_unknown_factor(
        name,
        "Approval information exists, but "
        "the applicable approval authority "
        "could not be established.",
    )


# ==========================================
# FACTOR 5: TOKEN LIFECYCLE AND SECURITY
# ==========================================

def assess_security(
    report: dict,
) -> DifficultyFactor:

    name = "Token lifecycle and security"

    claims = get_supported_claims(
        report,
        [
            "security",
            "oauth_flow",
        ],
    )

    if not claims:

        return create_unknown_factor(
            name,
            "Security and token lifecycle "
            "requirements were not established.",
        )

    advanced_claims = find_matching_claims(
        claims,
        [
            "requires mutual tls",
            "must use mutual tls",
            "requires hardware-backed",
            "requires signed client assertions",
        ],
    )

    if advanced_claims:

        return create_factor(
            name,
            3,
            "Advanced security mechanisms "
            "are documented as required "
            "for an applicable scenario.",
            advanced_claims,
            report,
        )

    lifecycle_claims = find_matching_claims(
        claims,
        [
            "refresh token",
            "token rotation",
            "token expiration",
            "access token expires",
            "token revocation",
        ],
    )

    if lifecycle_claims:

        return create_factor(
            name,
            2,
            "Token lifecycle mechanisms are "
            "documented. Optional mechanisms "
            "may not apply to every integration.",
            lifecycle_claims,
            report,
        )

    basic_claims = find_matching_claims(
        claims,
        [
            "state parameter",
            "https",
            "client secret",
            "secure storage",
            "csrf",
        ],
    )

    if basic_claims:

        return create_factor(
            name,
            1,
            "Standard OAuth security mechanisms "
            "are documented.",
            basic_claims,
            report,
        )

    return create_unknown_factor(
        name,
        "Security complexity could not "
        "be classified reliably.",
    )


# ==========================================
# FACTOR 6: HUMAN INTERVENTION
# ==========================================

def assess_human_intervention(
    report: dict,
) -> DifficultyFactor:

    name = "Human intervention"

    claims = get_supported_claims(
        report,
        [
            "human_intervention",
            "approval",
            "app_registration",
        ],
    )

    if not claims:

        return create_unknown_factor(
            name,
            "Human intervention requirements "
            "were not established.",
        )

    extensive_claims = find_matching_claims(
        claims,
        [
            "requires manual review",
            "must complete identity verification",
            "requires business verification",
            "must submit your app for review",
        ],
    )

    if extensive_claims:

        return create_factor(
            name,
            3,
            "External review or verification "
            "may require substantial human "
            "involvement.",
            extensive_claims,
            report,
        )

    admin_claims = find_matching_claims(
        claims,
        [
            "requires admin approval",
            "administrator approval is required",
            "admin approval is required",
            "requires admin consent",
            "requires administrator approval",
        ],
    )

    if admin_claims:

        return create_factor(
            name,
            2,
            "Administrator participation is "
            "documented for an applicable scenario.",
            admin_claims,
            report,
        )

    basic_claims = find_matching_claims(
        claims,
        [
            "user must authorize",
            "user must grant",
            "user grants permission",
            "user consent",
            "user authorizes",
            "developer dashboard",
            "app management",
            "developer console",
        ],
    )

    if basic_claims:

        return create_factor(
            name,
            1,
            "Interactive setup or authorization "
            "is documented.",
            basic_claims,
            report,
        )

    return create_unknown_factor(
        name,
        "The required level of human "
        "intervention remains unclear.",
    )


# ==========================================
# FINAL DIFFICULTY CLASSIFICATION
# ==========================================

def difficulty_rating(score: int) -> str:
    if score <= 6:
        return "Easy"
    if score <= 12:
        return "Moderate"
    return "Hard"


def assess_difficulty(
    report: dict,
) -> DifficultyAssessment:

    factors = [
        assess_registration(report),
        assess_oauth_flow(report),
        assess_permissions(report),
        assess_approval_complexity(report),
        assess_security(report),
        assess_human_intervention(report),
    ]

    known_factors = [
        factor

        for factor in factors

        if factor.score is not None
    ]

    coverage = round(
        len(known_factors)
        / len(factors)
        * 100,
        1,
    )

    # Missing evidence must not be treated
    # as evidence of low complexity.

    if len(known_factors) != len(factors):

        return DifficultyAssessment(
            level="Unknown",
            score=None,
            maximum_score=MAX_DIFFICULTY_SCORE,
            coverage=coverage,
            confidence="Unknown",
            rubric_version=RUBRIC_VERSION,
            factors=factors,
            explanation=(
                f"{len(known_factors)} of "
                f"{len(factors)} difficulty factors "
                "could be assessed. Missing factors "
                "prevent an overall classification."
            ),
        )

    total_score = sum(
        factor.score
        for factor in known_factors
    )

    return DifficultyAssessment(
        level=difficulty_rating(total_score),
        score=total_score,
        maximum_score=MAX_DIFFICULTY_SCORE,
        coverage=coverage,
        confidence="Low",
        rubric_version=RUBRIC_VERSION,
        factors=factors,
        explanation=(
            f"Scored {total_score} out of "
            f"{MAX_DIFFICULTY_SCORE} using the "
            "internal difficulty rubric. "
            "This is a documentation-based heuristic, "
            "not an official provider rating or "
            "a measured implementation result. "
            "Conditional features may affect the score."
        ),
    )


# ==========================================
# ENGINEERING TIME ESTIMATES
# ==========================================

def create_time_estimate(
    minimum: float,
    maximum: float,
    description: str,
    evidence: list[AssessmentEvidence] | None = None,
) -> TimeEstimate:

    return TimeEstimate(
        minimum=minimum,
        maximum=maximum,
        unit="hours",
        basis="engineering_estimate",
        confidence="Low",
        description=description,
        assumptions=ESTIMATE_ASSUMPTIONS.copy(),
        exclusions=ESTIMATE_EXCLUSIONS.copy(),
        evidence=evidence or [],
    )


def create_engineering_task(
    name: str,
    description: str,
    minimum: float,
    maximum: float,
    automation: str,
    claims: list[dict],
    report: dict,
) -> EngineeringTask:

    evidence = collect_evidence(
        claims,
        report,
    )

    return EngineeringTask(
        name=name,
        description=description,

        # Included in the reference implementation,
        # not necessarily mandated by the provider.
        required="conditional",

        automation=automation,

        estimate=create_time_estimate(
            minimum,
            maximum,
            (
                "Illustrative developer effort for "
                "this implementation task."
            ),
            evidence,
        ),

        evidence=evidence,
    )


# ==========================================
# ENGINEERING EFFORT ASSESSMENT
# ==========================================

def assess_engineering_effort(
    report: dict,
    difficulty: DifficultyAssessment | None = None,
) -> EngineeringEffort:

    registration_claims = get_supported_claims(
        report,
        ["app_registration"],
    )

    oauth_claims = get_supported_claims(
        report,
        ["oauth_flow", "redirect_uri"],
    )

    permission_claims = get_supported_claims(
        report,
        ["permissions"],
    )

    security_claims = get_supported_claims(
        report,
        ["security", "oauth_flow"],
    )

    # A focused answer about an endpoint alone
    # is insufficient for an integration estimate.

    if not (
        registration_claims
        and oauth_claims
        and permission_claims
    ):

        return EngineeringEffort(
            total_estimate=TimeEstimate(
                description=(
                    "Unknown — insufficient coverage "
                    "of registration, OAuth flow "
                    "and permission requirements."
                ),
            ),
            tasks=[],
            assumptions=ESTIMATE_ASSUMPTIONS.copy(),
            exclusions=ESTIMATE_EXCLUSIONS.copy(),
            explanation=(
                "An implementation estimate was "
                "withheld because core integration "
                "requirements were not established."
            ),
        )

    tasks = [

        create_engineering_task(
            name="Application registration",
            description=(
                "Create or configure the application "
                "and obtain its client configuration."
            ),
            minimum=0.25,
            maximum=0.75,
            automation="partially_automatable",
            claims=registration_claims,
            report=report,
        ),

        create_engineering_task(
            name="Redirect URI configuration",
            description=(
                "Configure and validate the callback "
                "URL for the selected OAuth flow."
            ),
            minimum=0.25,
            maximum=0.5,
            automation="partially_automatable",
            claims=oauth_claims,
            report=report,
        ),

        create_engineering_task(
            name="Scope and permission configuration",
            description=(
                "Identify and configure the minimum "
                "permissions required by the integration."
            ),
            minimum=0.25,
            maximum=0.75,
            automation="partially_automatable",
            claims=permission_claims,
            report=report,
        ),

        create_engineering_task(
            name="OAuth authorization implementation",
            description=(
                "Implement the authorization request, "
                "callback handling and token exchange "
                "for the selected flow."
            ),
            minimum=0.75,
            maximum=1.5,
            automation="automatable",
            claims=oauth_claims,
            report=report,
        ),

        create_engineering_task(
            name="Token storage and security",
            description=(
                "Implement appropriate token storage "
                "and applicable security controls."
            ),
            minimum=0.5,
            maximum=1.0,
            automation="partially_automatable",
            claims=security_claims,
            report=report,
        ),

        create_engineering_task(
            name="Integration testing",
            description=(
                "Test authorization, token handling, "
                "permission failures and an authorized "
                "API request using a test account."
            ),
            minimum=0.5,
            maximum=1.5,
            automation="partially_automatable",
            claims=oauth_claims,
            report=report,
        ),
    ]

    # Add token lifecycle effort only when
    # relevant mechanisms are documented.

    lifecycle_claims = find_matching_claims(
        security_claims,
        [
            "refresh token",
            "token rotation",
            "access token expires",
            "token expiration",
        ],
    )

    if lifecycle_claims:

        tasks.append(
            create_engineering_task(
                name="Token lifecycle handling",
                description=(
                    "Implement refresh or rotation "
                    "handling if enabled or required "
                    "for the selected integration."
                ),
                minimum=0.5,
                maximum=1.5,
                automation="automatable",
                claims=lifecycle_claims,
                report=report,
            )
        )

    # Additional engineering effort for
    # preparing a complex integration.
    # External review waiting time is excluded.

    if (
        difficulty is not None
        and difficulty.level == "Hard"
    ):

        tasks.append(
            create_engineering_task(
                name="Additional integration preparation",
                description=(
                    "Investigate advanced requirements "
                    "and prepare applicable technical "
                    "configuration or documentation."
                ),
                minimum=1.0,
                maximum=3.0,
                automation="partially_automatable",
                claims=get_supported_claims(
                    report,
                    [
                        "approval",
                        "security",
                        "permissions",
                    ],
                ),
                report=report,
            )
        )

    minimum = round(
        sum(
            task.estimate.minimum or 0

            for task in tasks
        ),
        2,
    )

    maximum = round(
        sum(
            task.estimate.maximum or 0

            for task in tasks
        ),
        2,
    )

    evidence = collect_evidence(
        registration_claims
        + oauth_claims
        + permission_claims
        + security_claims,
        report,
    )

    total_estimate = create_time_estimate(
        minimum,
        maximum,
        (
            f"Approximately {minimum:g}–"
            f"{maximum:g} developer-hours for "
            "a reference OAuth integration. "
            "Excludes external approval waiting time."
        ),
        evidence,
    )

    return EngineeringEffort(
        total_estimate=total_estimate,
        tasks=tasks,
        prerequisites=[
            "Authorized provider account.",
            "Existing backend application.",
            "Access to application configuration.",
            "A suitable test environment.",
        ],
        assumptions=ESTIMATE_ASSUMPTIONS.copy(),
        exclusions=ESTIMATE_EXCLUSIONS.copy(),
        explanation=(
            "The total is the sum of illustrative "
            "task-level engineering estimates. "
            "Documentation supports the existence "
            "of relevant integration mechanisms, "
            "not the numerical duration estimates. "
            "These estimates have not been calibrated "
            "against measured implementation times."
        ),
    )


# ==========================================
# AGENT CAPABILITY UTILITIES
# ==========================================

def create_capability(
    action: str,
    automation: str,
    description: str,
    prerequisites: list[str],
    restrictions: list[str],
    claims: list[dict],
    report: dict,
) -> AgentCapability:

    return AgentCapability(
        action=action,
        automation=automation,
        description=description,
        prerequisites=prerequisites,
        restrictions=restrictions,
        evidence=collect_evidence(
            claims,
            report,
        ),
    )


# ==========================================
# AGENT CAPABILITY ASSESSMENT
# ==========================================

def assess_agent_capabilities(
    report: dict,
) -> AgentAssessment:

    registration_claims = get_supported_claims(
        report,
        ["app_registration"],
    )

    oauth_claims = get_supported_claims(
        report,
        ["oauth_flow", "redirect_uri"],
    )

    permission_claims = get_supported_claims(
        report,
        ["permissions"],
    )

    security_claims = get_supported_claims(
        report,
        ["security", "oauth_flow"],
    )

    approval_claims = get_supported_claims(
        report,
        ["approval", "human_intervention"],
    )

    api_claims = get_supported_claims(
        report,
        ["agent_capabilities"],
    )

    capabilities = []

    human_actions = []

    limitations = [
        "Automation classifications describe "
        "potential engineering capabilities, "
        "not tools already implemented by APM.",

        "An AI agent must not bypass OAuth consent "
        "or administrator approval.",

        "Credentials and tokens must be handled "
        "through an authorized secure runtime.",

        "Provider access is limited by granted "
        "permissions and applicable policies.",

        "No real OAuth installation or provider "
        "approval has been tested.",
    ]

    # --------------------------------------
    # APPLICATION REGISTRATION
    # --------------------------------------

    capabilities.append(
        create_capability(
            action="Prepare application registration",

            automation=(
                "partially_automatable"
                if registration_claims
                else "unknown"
            ),

            description=(
                "An agent can potentially prepare "
                "registration instructions and "
                "configuration values. Actual app "
                "creation requires authorized access "
                "and a supported interface."
            ),

            prerequisites=[
                "Provider documentation.",
                "Authorized developer account.",
            ],

            restrictions=[
                "Do not assume an app registration "
                "API exists.",

                "Do not bypass account verification "
                "or provider access restrictions.",
            ],

            claims=registration_claims,

            report=report,
        )
    )

    if registration_claims:

        human_actions.append(
            "Ensure an authorized account owner "
            "can create or configure the application."
        )

    # --------------------------------------
    # SCOPE CONFIGURATION
    # --------------------------------------

    capabilities.append(
        create_capability(
            action="Recommend OAuth scopes",

            automation=(
                "automatable"
                if permission_claims
                else "unknown"
            ),

            description=(
                "An agent can map documented "
                "permissions to intended application "
                "features and recommend least-privilege "
                "scope configurations."
            ),

            prerequisites=[
                "Documented provider permissions.",
                "A defined integration use case.",
            ],

            restrictions=[
                "Recommendations require review.",
                "The agent cannot grant itself "
                "additional permissions.",
            ],

            claims=permission_claims,

            report=report,
        )
    )

    # --------------------------------------
    # AUTHORIZATION REQUEST
    # --------------------------------------

    authorization_claims = find_matching_claims(
        oauth_claims,
        [
            "authorization endpoint",
            "authorization url",
            "authorization request",
            "authorize?",
            "authorization code",
        ],
    )

    capabilities.append(
        create_capability(
            action="Prepare OAuth authorization request",

            automation=(
                "automatable"
                if authorization_claims
                else "unknown"
            ),

            description=(
                "An agent can potentially construct "
                "an authorization request using "
                "documented endpoints and parameters."
            ),

            prerequisites=[
                "Valid client configuration.",
                "Documented authorization endpoint.",
                "Correct redirect URI.",
                "Required security parameters.",
            ],

            restrictions=[
                "The authorization request must "
                "respect the selected OAuth flow.",

                "Constructing a request does not "
                "grant authorization.",
            ],

            claims=authorization_claims,

            report=report,
        )
    )

    # --------------------------------------
    # USER CONSENT
    # --------------------------------------

    consent_claims = find_matching_claims(
        approval_claims + oauth_claims,
        [
            "user consent",
            "user must authorize",
            "user must grant",
            "user grants permission",
            "user authorizes",
            "consent screen",
        ],
    )

    capabilities.append(
        create_capability(
            action="Grant interactive OAuth consent",

            automation=(
                "human_required"
                if consent_claims
                else "unknown"
            ),

            description=(
                "Where interactive consent applies, "
                "authorization must come from the "
                "appropriate user or authorized party."
            ),

            prerequisites=[
                "Authorized user.",
                "Valid authorization request.",
            ],

            restrictions=[
                "An agent must not approve consent "
                "on behalf of an unauthorized user.",

                "Existing grants and non-interactive "
                "flows may behave differently.",
            ],

            claims=consent_claims,

            report=report,
        )
    )

    if consent_claims:

        human_actions.append(
            "Complete interactive OAuth consent "
            "when required by the selected flow."
        )

    # --------------------------------------
    # TOKEN EXCHANGE
    # --------------------------------------

    token_claims = find_matching_claims(
        oauth_claims,
        [
            "token endpoint",
            "exchange the code",
            "exchange an authorization code",
            "exchange the authorization code",
            "oauth.v2.access",
            "access_token",
        ],
    )

    capabilities.append(
        create_capability(
            action="Exchange authorization code",

            automation=(
                "automatable"
                if token_claims
                else "unknown"
            ),

            description=(
                "An authorized backend can automate "
                "the token exchange when the provider "
                "documents an applicable code flow."
            ),

            prerequisites=[
                "Valid authorization code.",
                "Required client authentication.",
                "Applicable OAuth security parameters.",
            ],

            restrictions=[
                "Never expose client secrets "
                "in frontend code or agent prompts.",

                "Use the documented token endpoint.",
            ],

            claims=token_claims,

            report=report,
        )
    )

    # --------------------------------------
    # TOKEN LIFECYCLE
    # --------------------------------------

    lifecycle_claims = find_matching_claims(
        security_claims,
        [
            "refresh token",
            "token rotation",
            "refresh_token",
        ],
    )

    capabilities.append(
        create_capability(
            action="Manage token refresh or rotation",

            automation=(
                "automatable"
                if lifecycle_claims
                else "unknown"
            ),

            description=(
                "An authorized backend can implement "
                "documented refresh or rotation "
                "mechanisms where supported and enabled."
            ),

            prerequisites=[
                "Applicable token lifecycle mechanism.",
                "Valid credentials.",
                "Secure token storage.",
            ],

            restrictions=[
                "Refresh behavior is provider-specific.",
                "Do not assume tokens expire by default.",
                "Do not assume refresh tokens are issued.",
            ],

            claims=lifecycle_claims,

            report=report,
        )
    )

    # --------------------------------------
    # ADMINISTRATOR APPROVAL
    # --------------------------------------

    admin_claims = find_matching_claims(
        approval_claims,
        [
            "admin approval",
            "administrator approval",
            "admin consent",
            "administrator consent",
            "workspace administrator",
            "organization administrator",
        ],
    )

    capabilities.append(
        create_capability(
            action="Obtain administrator approval",

            automation=(
                "human_required"
                if admin_claims
                else "unknown"
            ),

            description=(
                "An agent may prepare an approval "
                "request, but cannot independently "
                "grant administrator authorization."
            ),

            prerequisites=[
                "Applicable approval requirement.",
                "Authorized administrator.",
            ],

            restrictions=[
                "Administrator approval must not "
                "be bypassed.",

                "Approval may depend on workspace "
                "or organization policy.",
            ],

            claims=admin_claims,

            report=report,
        )
    )

    if admin_claims:

        human_actions.append(
            "Obtain administrator approval if "
            "required by the selected permissions "
            "or organization policy."
        )

    # --------------------------------------
    # PROVIDER AND MARKETPLACE REVIEW
    # --------------------------------------

    review_claims = find_matching_claims(
        approval_claims,
        [
            "app review",
            "provider review",
            "marketplace review",
            "marketplace approval",
            "application verification",
            "app verification",
            "submit your app for review",
        ],
    )

    capabilities.append(
        create_capability(
            action="Prepare provider review submission",

            automation=(
                "partially_automatable"
                if review_claims
                else "unknown"
            ),

            description=(
                "An agent may assist with technical "
                "documentation and review preparation. "
                "Submission and approval depend on "
                "the applicable provider process."
            ),

            prerequisites=[
                "Documented review requirements.",
                "Authorized application owner.",
                "Applicable review materials.",
            ],

            restrictions=[
                "Do not fabricate compliance claims.",
                "Do not guarantee provider approval.",
                "Do not treat marketplace listing "
                "as universally mandatory.",
            ],

            claims=review_claims,

            report=report,
        )
    )

    if review_claims:

        human_actions.append(
            "Review and authorize provider "
            "submission materials when applicable."
        )

    # --------------------------------------
    # AUTHORIZED API OPERATIONS
    # --------------------------------------

    capabilities.append(
        create_capability(
            action="Execute authorized API operations",

            automation=(
                "automatable"
                if api_claims
                else "unknown"
            ),

            description=(
                "An agent may execute documented API "
                "operations through an authorized "
                "integration runtime."
            ),

            prerequisites=[
                "Valid access token.",
                "Required permissions.",
                "Documented API operation.",
                "An implemented execution tool.",
            ],

            restrictions=[
                "Only perform authorized operations.",
                "Respect rate limits and provider policy.",
                "OAuth access does not imply access "
                "to every provider API.",
                "APM research tools do not themselves "
                "execute provider business operations.",
            ],

            claims=api_claims,

            report=report,
        )
    )

    # Remove duplicate human-action entries.

    human_actions = list(
        dict.fromkeys(human_actions)
    )

    known_capabilities = sum(
        capability.automation != "unknown"

        for capability in capabilities
    )

    return AgentAssessment(
        capabilities=capabilities,
        human_actions=human_actions,
        limitations=limitations,
        summary=(
            f"{known_capabilities} of "
            f"{len(capabilities)} capability areas "
            "have relevant supporting documentation. "
            "Automation classifications are engineering "
            "judgments and have not been validated "
            "through real provider execution."
        ),
    )


# ==========================================
# PUBLIC ASSESSMENT ENTRY POINT
# ==========================================

def assess_integration(report: dict) -> dict:
    """
    Generate and validate the complete integration assessment.

    Includes all required IntegrationAssessment fields.
    """

    # Local import avoids a circular dependency if
    # approval.py imports helpers from assessment.py.
    from app.quality.approval import assess_approval

    provider = str(
        report.get("provider", "")
    ).strip().lower()

    if not provider:
        raise ValueError("Report provider is required.")

    difficulty = assess_difficulty(report)

    engineering_effort = assess_engineering_effort(
        report,
        difficulty,
    )

    agent_access = assess_agent_capabilities(report)

    approval = assess_approval(report)

    assessment = IntegrationAssessment.model_validate({
        "provider": provider,
        "difficulty": difficulty,
        "engineering_effort": engineering_effort,
        "approval": approval,
        "agent_access": agent_access,
        "limitations": [
            "Difficulty scoring uses an evidence-based heuristic.",
            "Engineering estimates are planning assumptions.",
            "External approval waiting time is excluded from engineering effort.",
            "Unknown requirements must not be interpreted as unnecessary.",
            "Documentation research does not prove successful OAuth installation.",
            "Machine verification is not independent human verification.",
        ],
        "generated_at": utc_now(),
    })

    return assessment.model_dump(mode="json")
