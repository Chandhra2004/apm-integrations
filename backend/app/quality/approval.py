
import re

from app.quality.schemas import (
    ApprovalAssessment,
    ApprovalRequirement,
    TimeEstimate,
)

from app.quality.assessment import (
    normalize,
    get_supported_claims,
    collect_evidence,
    assess_integration,
)

from app.quality.schemas import (
    IntegrationAssessment,
)


# ==========================================
# APPROVAL AUTHORITY CONFIGURATION
# ==========================================

APPROVAL_CONFIG = {

    "end_user": {

        "name": "OAuth user consent",

        "terms": [
            "user consent",
            "user authorization",
            "user must authorize",
            "user must grant",
            "user grants permission",
            "user authorizes",
            "user approves",
            "resource owner",
            "consent screen",
            "interactive consent",
        ],

        "description": (
            "Authorization granted by the "
            "appropriate user or resource owner."
        ),

        "actions": [
            "Open the applicable authorization request.",
            "Review the requested permissions.",
            "Authorize access if appropriate.",
        ],
    },

    "workspace_admin": {

        "name": "Workspace administrator approval",

        "terms": [
            "workspace admin",
            "workspace administrator",
            "workspace owner",
            "workspace approval",
            "workspace app approval",
            "team administrator",
            "team admin",
            "workspace policy",
        ],

        "description": (
            "Approval controlled by the "
            "workspace or team administrator."
        ),

        "actions": [
            "Identify applicable workspace policies.",
            "Prepare an installation or approval request.",
            "Obtain authorization from the appropriate "
            "workspace administrator if required.",
        ],
    },

    "organization_admin": {

        "name": "Organization administrator approval",

        "terms": [
            "organization admin",
            "organization administrator",
            "organization owner",
            "enterprise admin",
            "enterprise administrator",
            "tenant administrator",
            "tenant admin",
            "organization approval",
            "organization policy",
            "enterprise policy",
            "tenant-wide consent",
        ],

        "description": (
            "Approval controlled by an organization, "
            "enterprise or tenant administrator."
        ),

        "actions": [
            "Identify organization-level access policies.",
            "Prepare the applicable approval request.",
            "Obtain authorization from the appropriate "
            "organization administrator if required.",
        ],
    },

    "provider": {

        "name": "Provider application verification",

        "terms": [
            "provider approval",
            "provider review",
            "application verification",
            "app verification",
            "oauth verification",
            "oauth app verification",
            "app review",
            "application review",
            "security assessment",
            "security review",
            "verification process",
            "verification review",
        ],

        "description": (
            "Application verification, security review "
            "or other approval performed by the provider."
        ),

        "actions": [
            "Identify the applicable verification process.",
            "Prepare documented submission materials.",
            "Submit through the authorized provider process.",
            "Respond to provider requests when necessary.",
        ],
    },

    "marketplace": {

        "name": "Marketplace review",

        "terms": [
            "marketplace review",
            "marketplace approval",
            "marketplace listing",
            "marketplace submission",
            "app marketplace",
            "app directory review",
            "app directory listing",
            "app store review",
            "public listing review",
        ],

        "description": (
            "Review associated with listing or "
            "distributing an application through "
            "a provider marketplace."
        ),

        "actions": [
            "Determine whether marketplace distribution "
            "is part of the intended integration.",
            "Review applicable listing requirements.",
            "Prepare and submit listing materials "
            "if required.",
        ],
    },
}


# ==========================================
# REQUIREMENT CLASSIFICATION PATTERNS
# ==========================================

NEGATIVE_PATTERNS = [
    r"\bnot required\b",
    r"\bnot mandatory\b",
    r"\bdoes not require\b",
    r"\bdo not require\b",
    r"\bno approval is required\b",
    r"\bno verification is required\b",
    r"\bwithout requiring approval\b",
    r"\bwithout approval\b",
    r"\bwithout verification\b",
]

OPTIONAL_PATTERNS = [
    r"\bis optional\b",
    r"\bare optional\b",
    r"\boptionally\b",
    r"\bvoluntary\b",
    r"\bnot compulsory\b",
]

CONDITIONAL_PATTERNS = [
    r"\bif\b",
    r"\bwhen\b",
    r"\bdepending on\b",
    r"\bdepends on\b",
    r"\bonly if\b",
    r"\bonly when\b",
    r"\bmay require\b",
    r"\bmay be required\b",
    r"\bcan require\b",
    r"\bin some cases\b",
    r"\bfor certain\b",
    r"\bfor restricted\b",
    r"\bfor sensitive\b",
    r"\bunless\b",
    r"\bsubject to\b",
    r"\bwhere applicable\b",
    r"\bfor public\b",
    r"\bfor external\b",
    r"\bfor marketplace\b",
]

REQUIRED_PATTERNS = [
    r"\bmust\b",
    r"\bis required\b",
    r"\bare required\b",
    r"\brequires\b",
    r"\brequire\b",
    r"\bmandatory\b",
    r"\bnecessary\b",
    r"\bprerequisite\b",
    r"\bcannot proceed without\b",
]

UNCERTAINTY_PATTERNS = [
    r"\bnot established\b",
    r"\bnot documented\b",
    r"\bnot confirmed\b",
    r"\bnot specified\b",
    r"\bunclear\b",
    r"\bunknown\b",
    r"\binsufficient evidence\b",
    r"\bcannot determine\b",
    r"\bnot enough information\b",
]


# ==========================================
# TIMELINE CONFIGURATION
# ==========================================

NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "fourteen": 14,
    "thirty": 30,
}

NUMBER_PATTERN = (
    r"(?:\d+(?:\.\d+)?|"
    + "|".join(NUMBER_WORDS.keys())
    + r")"
)

UNIT_PATTERN = (
    r"(?:business\s+|working\s+|calendar\s+)?"
    r"(?:minutes?|hours?|days?|weeks?)"
)

RANGE_PATTERN = re.compile(
    rf"\b({NUMBER_PATTERN})"
    rf"\s*(?:-|–|—|to|and)\s*"
    rf"({NUMBER_PATTERN})"
    rf"\s+({UNIT_PATTERN})\b",
    re.IGNORECASE,
)

SINGLE_DURATION_PATTERN = re.compile(
    rf"\b({NUMBER_PATTERN})"
    rf"\s+({UNIT_PATTERN})\b",
    re.IGNORECASE,
)

APPROVAL_DURATION_TERMS = [
    "approval time",
    "approval takes",
    "approval can take",
    "approval may take",
    "approval process takes",
    "approval process can take",
    "review time",
    "review takes",
    "review can take",
    "review may take",
    "review process takes",
    "review process can take",
    "verification takes",
    "verification can take",
    "verification may take",
    "verification process takes",
    "verification process can take",
    "processing time",
    "review within",
    "approved within",
    "approval within",
    "verification within",
    "review is completed",
]

NON_APPROVAL_DURATION_TERMS = [
    "access token",
    "refresh token",
    "token rotation",
    "token expiration",
    "token expiry",
    "authorization code expires",
    "authorization code lifetime",
    "session expires",
    "session duration",
    "rate limit",
    "request timeout",
    "token lifetime",
    "trial period",
    "retention period",
    "resubmit within",
    "respond within",
    "response deadline",
    "submission deadline",
]


# ==========================================
# GENERAL UTILITIES
# ==========================================

def matches_pattern(
    text: str,
    patterns: list[str],
) -> bool:

    return any(
        re.search(
            pattern,
            text,
            flags=re.IGNORECASE,
        )

        for pattern in patterns
    )


def contains_term(
    text: str,
    terms: list[str],
) -> bool:

    text = normalize(text)

    return any(
        re.search(
            r"\b" + re.escape(term) + r"\b",
            text,
        )

        for term in terms
    )


def parse_number(value: str) -> float:

    value = normalize(value)

    if value in NUMBER_WORDS:

        return float(
            NUMBER_WORDS[value]
        )

    return float(value)


def normalize_unit(value: str) -> str:

    value = normalize(value)

    value = re.sub(
        r"^(business|working|calendar)\s+",
        "",
        value,
    )

    if value.startswith("minute"):
        return "minutes"

    if value.startswith("hour"):
        return "hours"

    if value.startswith("day"):
        return "days"

    if value.startswith("week"):
        return "weeks"

    raise ValueError(
        f"Unsupported duration unit: {value}"
    )


def unique_strings(
    values: list[str],
) -> list[str]:

    return list(
        dict.fromkeys(
            value.strip()

            for value in values

            if value and value.strip()
        )
    )


# ==========================================
# APPROVAL AUTHORITY IDENTIFICATION
# ==========================================

def identify_authorities(
    statement: str,
) -> list[str]:
    """
    Identify explicitly mentioned approval
    authorities.

    Generic administrator approval is not
    automatically assigned to a workspace
    or organization.
    """

    authorities = []

    for authority, config in APPROVAL_CONFIG.items():

        if contains_term(
            statement,
            config["terms"],
        ):

            authorities.append(
                authority
            )

    # Marketplace-specific review should
    # not automatically become a separate
    # general provider review.

    if (
        "marketplace" in authorities
        and "provider" in authorities
    ):

        explicit_provider_terms = [
            "provider approval",
            "provider review",
            "oauth verification",
            "application verification",
            "security assessment",
            "security review",
        ]

        if not contains_term(
            statement,
            explicit_provider_terms,
        ):

            authorities.remove(
                "provider"
            )

    return authorities


def get_authority_claims(
    report: dict,
    authority: str,
) -> list[dict]:
    """
    Only use supported claims with valid
    source references.

    Exclude ambiguous statements that
    mention multiple approval authorities.
    """

    categories = [
        "approval",
        "human_intervention",
    ]

    # User consent may also be documented
    # in the OAuth flow itself.

    if authority == "end_user":

        categories.append(
            "oauth_flow"
        )

    claims = get_supported_claims(
        report,
        categories,
    )

    matched = []

    for claim in claims:

        statement = claim.get(
            "statement",
            "",
        )

        authorities = identify_authorities(
            statement
        )

        if authorities == [authority]:

            matched.append(claim)

    return matched


# ==========================================
# REQUIREMENT STATUS CLASSIFICATION
# ==========================================

def classify_statement(
    statement: str,
) -> str:
    """
    Conservative classification of one
    approval-related statement.

    This is a deterministic heuristic,
    not semantic proof.
    """

    text = normalize(statement)

    if not text:
        return "unknown"

    if matches_pattern(
        text,
        UNCERTAINTY_PATTERNS,
    ):

        return "unknown"

    conditional = matches_pattern(
        text,
        CONDITIONAL_PATTERNS,
    )

    negative = matches_pattern(
        text,
        NEGATIVE_PATTERNS,
    )

    optional = matches_pattern(
        text,
        OPTIONAL_PATTERNS,
    )

    required = matches_pattern(
        text,
        REQUIRED_PATTERNS,
    )

    # Preserve conditions before considering
    # unconditional requirement labels.

    if conditional:

        return "conditional"

    # Statements with multiple clauses can
    # contain unrelated or conflicting rules.

    if (
        negative
        and re.search(
            r"\b(but|however|although|whereas)\b",
            text,
        )
    ):

        return "unknown"

    if negative and optional:

        return "optional"

    if negative:

        return "not_required"

    if optional:

        return "optional"

    if required:

        return "required"

    # Descriptions of interactive consent
    # indicate an authorization mechanism,
    # but do not prove universal necessity.

    if contains_term(
        text,
        [
            "user grants permission",
            "user authorizes",
            "user approves",
        ],
    ):

        return "conditional"

    return "unknown"


def classify_requirement(
    claims: list[dict],
) -> tuple[str, list[str]]:

    if not claims:

        return (
            "unknown",
            [
                "No supported approval requirement "
                "was established for this authority."
            ],
        )

    statuses = {
        classify_statement(
            claim.get("statement", "")
        )

        for claim in claims
    }

    statuses.discard(
        "unknown"
    )

    if not statuses:

        return (
            "unknown",
            [
                "Relevant documentation was found, "
                "but the requirement status remains "
                "unclear."
            ],
        )

    if len(statuses) == 1:

        status = next(
            iter(statuses)
        )

        return status, []

    # Do not select one rule when evidence
    # indicates different approval scenarios.

    return (
        "unknown",
        [
            "Retrieved claims describe different "
            "or potentially conflicting approval "
            "requirements.",

            "Confirm the intended scopes, account "
            "type and distribution scenario before "
            "classifying the requirement.",
        ],
    )


# ==========================================
# APPROVAL CONDITIONS
# ==========================================

def extract_conditions(
    claims: list[dict],
) -> str:

    conditions = []

    for claim in claims:

        statement = claim.get(
            "statement",
            "",
        ).strip()

        if matches_pattern(
            statement,
            CONDITIONAL_PATTERNS,
        ):

            # Preserve the original statement
            # rather than guessing the condition.

            conditions.append(
                statement
            )

    conditions = unique_strings(
        conditions
    )

    if conditions:

        return " ".join(
            conditions[:5]
        )

    return (
        "Applies to the scenario described "
        "in the cited documentation. "
        "Confirm applicability to the intended "
        "integration."
    )


# ==========================================
# REQUIRED MATERIALS
# ==========================================

MATERIAL_TERMS = {

    "Privacy policy": [
        "privacy policy",
        "privacy notice",
    ],

    "Terms of service": [
        "terms of service",
        "terms and conditions",
    ],

    "Application demonstration": [
        "demo video",
        "demonstration video",
        "video demonstration",
        "screen recording",
    ],

    "Scope justification": [
        "scope justification",
        "justify the scopes",
        "scope usage justification",
        "explain why each scope",
    ],

    "Security assessment": [
        "security assessment",
        "security audit",
        "security questionnaire",
    ],

    "Domain ownership verification": [
        "domain verification",
        "verify domain ownership",
        "verified domain",
    ],

    "Business verification": [
        "business verification",
        "verify your business",
    ],

    "Application screenshots": [
        "application screenshots",
        "app screenshots",
        "screenshots",
    ],

    "Test credentials": [
        "test credentials",
        "test account credentials",
        "reviewer credentials",
    ],

    "Application description": [
        "application description",
        "app description",
        "listing description",
    ],

    "Support contact": [
        "support email",
        "support contact",
        "support url",
    ],
}


def extract_required_materials(
    claims: list[dict],
) -> list[str]:
    """
    Extract candidate materials only from
    supported statements classified as
    required or conditional.

    Keep the original statement to preserve
    its conditions and context.
    """

    materials = []

    for claim in claims:

        statement = claim.get(
            "statement",
            "",
        )

        status = classify_statement(
            statement
        )

        if status not in (
            "required",
            "conditional",
        ):

            continue

        # Avoid treating explicitly negated
        # or optional materials as mandatory.

        if matches_pattern(
            statement,
            NEGATIVE_PATTERNS
            + OPTIONAL_PATTERNS,
        ):

            continue

        if not matches_pattern(
            statement,
            REQUIRED_PATTERNS,
        ):

            continue

        for material, terms in MATERIAL_TERMS.items():

            if contains_term(
                statement,
                terms,
            ):

                materials.append(
                    f"{material} — {statement}"
                )

    return unique_strings(
        materials
    )


# ==========================================
# TIMELINE SAFETY CHECKS
# ==========================================

def is_approval_duration(
    text: str,
) -> bool:
    """
    Reject token lifetimes, deadlines and
    unrelated numerical durations.
    """

    text = normalize(text)

    if not contains_term(
        text,
        APPROVAL_DURATION_TERMS,
    ):

        return False

    if contains_term(
        text,
        NON_APPROVAL_DURATION_TERMS,
    ):

        return False

    if matches_pattern(
        text,
        UNCERTAINTY_PATTERNS,
    ):

        return False

    return True


def get_timeline_claims(
    report: dict,
    authority: str,
) -> list[dict]:

    claims = get_supported_claims(
        report,
        ["approval_timeline"],
    )

    matched = []

    for claim in claims:

        statement = claim.get(
            "statement",
            "",
        )

        authorities = identify_authorities(
            statement
        )

        if authorities != [authority]:

            continue

        if not is_approval_duration(
            statement
        ):

            continue

        matched.append(
            claim
        )

    return matched


# ==========================================
# DURATION EXTRACTION
# ==========================================

def extract_duration(
    text: str,
) -> dict | None:
    """
    Parse explicitly documented durations.

    Supports:
    - 2 to 4 weeks
    - 3–5 business days
    - up to 10 days
    - at least 2 weeks
    - approximately 24 hours

    Does not convert months into days.
    Does not invent missing range boundaries.
    """

    text = normalize(text)

    if not is_approval_duration(
        text
    ):

        return None

    range_matches = list(
        RANGE_PATTERN.finditer(text)
    )

    if len(range_matches) > 1:

        return None

    if len(range_matches) == 1:

        match = range_matches[0]

        minimum = parse_number(
            match.group(1)
        )

        maximum = parse_number(
            match.group(2)
        )

        raw_unit = match.group(3)

        if minimum > maximum:

            return None

        # Reject multiple independent durations.

        remaining = (
            text[:match.start()]
            + " "
            + text[match.end():]
        )

        if SINGLE_DURATION_PATTERN.search(
            remaining
        ):

            return None

        return {
            "minimum": minimum,
            "maximum": maximum,
            "unit": normalize_unit(raw_unit),
            "raw_unit": raw_unit,
            "kind": "range",
        }

    single_matches = list(
        SINGLE_DURATION_PATTERN.finditer(text)
    )

    if len(single_matches) != 1:

        return None

    match = single_matches[0]

    number = parse_number(
        match.group(1)
    )

    raw_unit = match.group(2)

    prefix = text[
        max(0, match.start() - 45):
        match.start()
    ]

    if re.search(
        r"(?:up to|at most|within|"
        r"no more than|maximum of)\s*$",
        prefix,
    ):

        return {
            "minimum": None,
            "maximum": number,
            "unit": normalize_unit(raw_unit),
            "raw_unit": raw_unit,
            "kind": "upper_bound",
        }

    if re.search(
        r"(?:at least|minimum of|"
        r"no less than)\s*$",
        prefix,
    ):

        return {
            "minimum": number,
            "maximum": None,
            "unit": normalize_unit(raw_unit),
            "raw_unit": raw_unit,
            "kind": "lower_bound",
        }

    if re.search(
        r"(?:approximately|about|around|"
        r"typically|usually)\s*$",
        prefix,
    ):

        return {
            "minimum": number,
            "maximum": number,
            "unit": normalize_unit(raw_unit),
            "raw_unit": raw_unit,
            "kind": "approximate",
        }

    # A bare duration may be an example,
    # deadline or average rather than a
    # dependable approval estimate.
    # Leave it unparsed.

    return None


# ==========================================
# DOCUMENTED APPROVAL TIMELINE
# ==========================================

def assess_approval_timeline(
    report: dict,
    authority: str,
) -> TimeEstimate:

    claims = get_timeline_claims(
        report,
        authority,
    )

    if not claims:

        return TimeEstimate(
            description=(
                "Unknown — no supported "
                "authority-specific approval "
                "duration was established."
            ),
        )

    evidence = collect_evidence(
        claims,
        report,
    )

    parsed = []

    for claim in claims:

        statement = claim.get(
            "statement",
            "",
        )

        duration = extract_duration(
            statement
        )

        if duration is None:

            continue

        claim_evidence = collect_evidence(
            [claim],
            report,
        )

        # The duration must also appear
        # in an actual supporting quotation.

        matching_evidence = []

        for reference in claim_evidence:

            quote_duration = extract_duration(
                reference.quote
            )

            if quote_duration == duration:

                matching_evidence.append(
                    reference
                )

        if not matching_evidence:

            continue

        parsed.append({
            "duration": duration,
            "statement": statement,
            "evidence": matching_evidence,
        })

    if not parsed:

        return TimeEstimate(
            basis="unknown",
            confidence="Unknown",
            description=(
                "Relevant timeline information was "
                "found, but a reliable numerical "
                "duration could not be extracted "
                "from the supporting quotations."
            ),
            evidence=evidence,
        )

    signatures = {
        (
            item["duration"]["minimum"],
            item["duration"]["maximum"],
            item["duration"]["unit"],
            item["duration"]["raw_unit"],
            item["duration"]["kind"],
        )

        for item in parsed
    }

    if len(signatures) != 1:

        return TimeEstimate(
            basis="unknown",
            confidence="Unknown",
            description=(
                "Multiple documented durations "
                "were found. They may refer to "
                "different approval scenarios. "
                "No combined timeline is inferred."
            ),
            evidence=evidence,
        )

    selected = parsed[0]

    duration = selected["duration"]

    assumptions = [
        "Applies only to the approval scenario "
        "described in the cited documentation.",

        "Provider policies and processing "
        "times may change.",

        "This is not a guaranteed approval date.",
    ]

    if (
        "business" in duration["raw_unit"]
        or "working" in duration["raw_unit"]
    ):

        assumptions.append(
            "The documented duration uses "
            "business or working time, "
            "not calendar time."
        )

    if duration["kind"] == "approximate":

        assumptions.append(
            "The equal numeric bounds represent "
            "an approximate point estimate, "
            "not a guaranteed fixed duration."
        )

    return TimeEstimate(
        minimum=duration["minimum"],
        maximum=duration["maximum"],
        unit=duration["unit"],
        basis="provider_documented",
        confidence="Low",
        description=selected["statement"],
        assumptions=assumptions,
        exclusions=[
            "Other approval authorities.",
            "Additional review rounds unless documented.",
            "Time spent preparing submission materials.",
        ],
        evidence=selected["evidence"],
    )


# ==========================================
# INDIVIDUAL APPROVAL REQUIREMENT
# ==========================================

def assess_requirement(
    report: dict,
    authority: str,
) -> ApprovalRequirement:

    if authority not in APPROVAL_CONFIG:

        raise ValueError(
            f"Unsupported approval authority: "
            f"{authority}"
        )

    config = APPROVAL_CONFIG[
        authority
    ]

    claims = get_authority_claims(
        report,
        authority,
    )

    status, uncertainties = classify_requirement(
        claims
    )

    evidence = collect_evidence(
        claims,
        report,
    )

    statements = unique_strings([
        claim.get("statement", "")

        for claim in claims
    ])

    if statements:

        description = " ".join(
            statements[:5]
        )

    else:

        description = (
            config["description"]
            + " The applicable requirement "
            "has not been established."
        )

    if status in (
        "required",
        "conditional",
    ):

        actions = config["actions"].copy()

        # These are proposed workflow actions,
        # not verified provider-specific steps.

        human_action_required = True

    elif status in (
        "optional",
        "not_required",
    ):

        actions = []

        human_action_required = False

    else:

        actions = []

        human_action_required = None

    timeline = assess_approval_timeline(
        report,
        authority,
    )

    # If evidence establishes that a specific
    # approval path is unnecessary, do not
    # invent an approval duration.

    if (
        status == "not_required"
        and timeline.basis == "unknown"
    ):

        timeline = TimeEstimate(
            basis="not_applicable",
            description=(
                "Not applicable to the documented "
                "scenario in which this approval "
                "is not required."
            ),
            evidence=evidence,
        )

    elif (
        status == "not_required"
        and timeline.basis == "provider_documented"
    ):

        # Requirement and duration may describe
        # different scenarios.

        status = "unknown"

        human_action_required = None

        actions = []

        uncertainties.append(
            "The approval requirement and timeline "
            "may refer to different scenarios."
        )

        timeline = TimeEstimate(
            description=(
                "Unknown — applicability of the "
                "documented timeline needs review."
            ),
            evidence=timeline.evidence,
        )

    if (
        timeline.basis == "unknown"
        and status != "not_required"
    ):

        uncertainties.append(
            "No dependable approval duration "
            "has been established."
        )

    if status == "conditional":

        uncertainties.append(
            "Confirm that the documented condition "
            "applies to the intended integration."
        )

    if status != "unknown":

        uncertainties.append(
            "Requirement classification is based "
            "on deterministic text rules and "
            "requires scenario-specific review."
        )

    return ApprovalRequirement(
        name=config["name"],
        authority=authority,
        status=status,
        description=description,

        applies_when=(
            extract_conditions(claims)
            if claims
            else "Not established"
        ),

        required_actions=actions,

        required_materials=(
            extract_required_materials(claims)
            if status in (
                "required",
                "conditional",
            )
            else []
        ),

        human_action_required=(
            human_action_required
        ),

        timeline=timeline,

        evidence=evidence,

        uncertainties=unique_strings(
            uncertainties
        ),
    )


# ==========================================
# OVERALL APPROVAL TIMELINE
# ==========================================

def assess_overall_timeline(
    requirements: list[ApprovalRequirement],
) -> TimeEstimate:
    """
    Do not sum unrelated approval durations.

    Approval processes may be parallel,
    sequential, optional or scenario-specific.
    """

    if all(
        requirement.status == "not_required"

        for requirement in requirements
    ):

        return TimeEstimate(
            basis="not_applicable",
            description=(
                "No approval path is required "
                "for the documented scenario."
            ),
        )

    documented = [
        requirement

        for requirement in requirements

        if requirement.timeline.basis
        == "provider_documented"
    ]

    if documented:

        return TimeEstimate(
            basis="unknown",
            description=(
                "Individual approval timelines "
                "are available. A combined elapsed "
                "duration cannot be established "
                "without knowing the applicable "
                "approval paths and their order."
            ),
        )

    return TimeEstimate(
        basis="unknown",
        description=(
            "Unknown — no dependable overall "
            "approval duration was established."
        ),
    )


# ==========================================
# UNCLASSIFIED APPROVAL CLAIMS
# ==========================================

def find_unclassified_claims(
    report: dict,
) -> list[str]:

    claims = get_supported_claims(
        report,
        [
            "approval",
            "approval_timeline",
        ],
    )

    statements = []

    for claim in claims:

        statement = claim.get(
            "statement",
            "",
        )

        authorities = identify_authorities(
            statement
        )

        if len(authorities) != 1:

            statements.append(
                statement
            )

    return unique_strings(
        statements
    )


# ==========================================
# COMPLETE APPROVAL ASSESSMENT
# ==========================================

def assess_approval(
    report: dict,
) -> ApprovalAssessment:

    user_consent = assess_requirement(
        report,
        "end_user",
    )

    workspace_admin = assess_requirement(
        report,
        "workspace_admin",
    )

    organization_admin = assess_requirement(
        report,
        "organization_admin",
    )

    provider_review = assess_requirement(
        report,
        "provider",
    )

    marketplace_review = assess_requirement(
        report,
        "marketplace",
    )

    requirements = [
        user_consent,
        workspace_admin,
        organization_admin,
        provider_review,
        marketplace_review,
    ]

    required = [
        item.name

        for item in requirements

        if item.status == "required"
    ]

    conditional = [
        item.name

        for item in requirements

        if item.status == "conditional"
    ]

    optional = [
        item.name

        for item in requirements

        if item.status == "optional"
    ]

    not_required = [
        item.name

        for item in requirements

        if item.status == "not_required"
    ]

    unknown = [
        item.name

        for item in requirements

        if item.status == "unknown"
    ]

    summary_parts = []

    if required:

        summary_parts.append(
            "Classified as required for "
            "documented scenarios: "
            + ", ".join(required)
            + "."
        )

    if conditional:

        summary_parts.append(
            "Conditional approval paths: "
            + ", ".join(conditional)
            + "."
        )

    if optional:

        summary_parts.append(
            "Optional approval paths: "
            + ", ".join(optional)
            + "."
        )

    if not_required:

        summary_parts.append(
            "Not required for documented scenarios: "
            + ", ".join(not_required)
            + "."
        )

    if unknown:

        summary_parts.append(
            "Requirements needing confirmation: "
            + ", ".join(unknown)
            + "."
        )

    uncertainties = [

        "Approval requirements depend on the "
        "intended scopes, application type, "
        "account policies and distribution model.",

        "User consent is not equivalent to "
        "provider application verification.",

        "Marketplace listing review is not "
        "automatically required for every "
        "OAuth integration.",

        "A documented processing duration "
        "does not guarantee approval.",

        "Suggested actions are engineering "
        "guidance, not independently verified "
        "provider submission instructions.",

        "No real application submission or "
        "approval process has been tested.",
    ]

    unclassified = find_unclassified_claims(
        report
    )

    for statement in unclassified[:10]:

        uncertainties.append(
            "Approval authority needs manual "
            f"classification: {statement}"
        )

    overall_timeline = assess_overall_timeline(
        requirements
    )

    return ApprovalAssessment(
        user_consent=user_consent,

        workspace_admin_approval=(
            workspace_admin
        ),

        organization_admin_approval=(
            organization_admin
        ),

        provider_review=provider_review,

        marketplace_review=marketplace_review,

        overall_timeline=overall_timeline,

        summary=" ".join(
            summary_parts
        ),

        uncertainties=unique_strings(
            uncertainties
        ),
    )


# ==========================================
# COMBINED QUALITY ASSESSMENT
# ==========================================

def build_integration_assessment(
    report: dict,
) -> IntegrationAssessment:
    """
    Combine File 2 and File 3 into the
    complete quality assessment.

    This is the public entry point used
    later by the guide builder and service.
    """

    assessment = assess_integration(
        report
    )

    approval = assess_approval(
        report
    )

    assessment["approval"] = (
        approval.model_dump()
    )

    assessment["limitations"].extend([
        "Approval classification uses "
        "deterministic text heuristics.",

        "Approval authority and requirement "
        "conditions need scenario-specific review.",

        "Approval durations are extracted only "
        "from supported claims and matching "
        "source quotations.",

        "Individual approval durations are "
        "not automatically added together.",
    ])

    assessment["limitations"] = unique_strings(
        assessment["limitations"]
    )

    return IntegrationAssessment.model_validate(
        assessment
    )
