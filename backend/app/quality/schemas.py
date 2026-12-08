
from typing import Literal

from pydantic import (
    BaseModel,
    Field,
    model_validator,
)


# ==========================================
# TYPE DEFINITIONS
# ==========================================

DifficultyLevel = Literal[
    "Easy",
    "Moderate",
    "Hard",
    "Unknown",
]

ConfidenceLevel = Literal[
    "High",
    "Medium",
    "Low",
    "Unknown",
]

EstimateBasis = Literal[
    "engineering_estimate",
    "provider_documented",
    "unknown",
    "not_applicable",
]

RequirementStatus = Literal[
    "required",
    "conditional",
    "optional",
    "not_required",
    "unknown",
]

ApprovalAuthority = Literal[
    "end_user",
    "workspace_admin",
    "organization_admin",
    "provider",
    "marketplace",
    "unknown",
]

AutomationLevel = Literal[
    "automatable",
    "partially_automatable",
    "human_required",
    "unknown",
]

GuideOrigin = Literal[
    "prebuilt",
    "live_research",
]

ReviewStatus = Literal[
    "generated",
    "machine_checked",
    "human_reviewed",
    "needs_review",
]

EvaluationStatus = Literal[
    "PASS",
    "FAIL",
    "SKIPPED",
    "ERROR",
]


# ==========================================
# EVIDENCE REFERENCE
# ==========================================

class AssessmentEvidence(BaseModel):
    """
    References an existing evidence chunk
    from the research report.
    """

    source_id: str

    source_url: str

    quote: str = Field(
        min_length=1,
        max_length=2000,
    )


# ==========================================
# TIME ESTIMATE
# ==========================================

class TimeEstimate(BaseModel):
    """
    Represents a time estimate.

    Engineering estimates must not be presented
    as official provider guarantees.
    """

    minimum: float | None = Field(
        default=None,
        ge=0,
    )

    maximum: float | None = Field(
        default=None,
        ge=0,
    )

    unit: Literal[
        "minutes",
        "hours",
        "days",
        "weeks",
    ] | None = None

    basis: EstimateBasis = "unknown"

    confidence: ConfidenceLevel = "Unknown"

    description: str = "Unknown"

    assumptions: list[str] = Field(
        default_factory=list
    )

    exclusions: list[str] = Field(
        default_factory=list
    )

    evidence: list[AssessmentEvidence] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_range(self):

        if (
            self.minimum is not None
            and self.maximum is not None
            and self.minimum > self.maximum
        ):
            raise ValueError(
                "Minimum estimate cannot exceed "
                "maximum estimate."
            )

        if (
            self.minimum is not None
            or self.maximum is not None
        ) and self.unit is None:

            raise ValueError(
                "Numeric estimates require a unit."
            )

        if (
            self.basis == "engineering_estimate"
            and not self.assumptions
        ):
            raise ValueError(
                "Engineering estimates require "
                "explicit assumptions."
            )

        if (
            self.basis == "provider_documented"
            and not self.evidence
        ):
            raise ValueError(
                "Provider-documented estimates "
                "require supporting evidence."
            )

        if self.basis in (
            "unknown",
            "not_applicable",
        ):
            if (
                self.minimum is not None
                or self.maximum is not None
            ):
                raise ValueError(
                    "Unknown or non-applicable "
                    "estimates cannot contain "
                    "numeric durations."
                )

        return self


# ==========================================
# DIFFICULTY FACTOR
# ==========================================

class DifficultyFactor(BaseModel):
    """
    One factor in the integration
    difficulty scoring rubric.

    A missing score means that the factor
    could not be assessed.
    """

    name: str

    score: int | None = Field(
        default=None,
        ge=0,
        le=3,
    )

    maximum_score: int = Field(
        default=3,
        ge=1,
        le=3,
    )

    reason: str

    confidence: ConfidenceLevel = "Unknown"

    evidence: list[AssessmentEvidence] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_score(self):

        if (
            self.score is not None
            and self.score > self.maximum_score
        ):
            raise ValueError(
                "Factor score exceeds maximum score."
            )

        return self


# ==========================================
# DIFFICULTY ASSESSMENT
# ==========================================

class DifficultyAssessment(BaseModel):
    """
    Transparent difficulty classification
    based on documented integration factors.
    """

    level: DifficultyLevel = "Unknown"

    score: int | None = Field(
        default=None,
        ge=0,
    )

    maximum_score: int = Field(
        default=18,
        gt=0,
    )

    coverage: float = Field(
        default=0,
        ge=0,
        le=100,
    )

    confidence: ConfidenceLevel = "Unknown"

    rubric_version: str = "1.0"

    factors: list[DifficultyFactor] = Field(
        default_factory=list
    )

    explanation: str = (
        "Insufficient evidence to assess difficulty."
    )

    @model_validator(mode="after")
    def validate_total_score(self):

        if (
            self.score is not None
            and self.score > self.maximum_score
        ):
            raise ValueError(
                "Difficulty score exceeds maximum."
            )

        return self


# ==========================================
# APPROVAL REQUIREMENT
# ==========================================

class ApprovalRequirement(BaseModel):
    """
    Represents one consent or approval
    requirement.

    User consent, administrator approval,
    provider verification and marketplace
    review are separate concepts.
    """

    name: str

    authority: ApprovalAuthority

    status: RequirementStatus = "unknown"

    description: str

    applies_when: str = "Not established"

    required_actions: list[str] = Field(
        default_factory=list
    )

    required_materials: list[str] = Field(
        default_factory=list
    )

    human_action_required: bool | None = None

    timeline: TimeEstimate = Field(
        default_factory=TimeEstimate
    )

    evidence: list[AssessmentEvidence] = Field(
        default_factory=list
    )

    uncertainties: list[str] = Field(
        default_factory=list
    )


# ==========================================
# APPROVAL ASSESSMENT
# ==========================================

class ApprovalAssessment(BaseModel):
    """
    Separates the different approval paths
    instead of treating OAuth as one
    universal approval process.
    """

    user_consent: ApprovalRequirement

    workspace_admin_approval: ApprovalRequirement

    organization_admin_approval: ApprovalRequirement

    provider_review: ApprovalRequirement

    marketplace_review: ApprovalRequirement

    overall_timeline: TimeEstimate = Field(
        default_factory=TimeEstimate
    )

    summary: str = (
        "Approval requirements need confirmation."
    )

    uncertainties: list[str] = Field(
        default_factory=list
    )


# ==========================================
# ENGINEERING EFFORT
# ==========================================

class EngineeringTask(BaseModel):
    """
    One task involved in implementing
    an OAuth integration.
    """

    name: str

    description: str

    required: RequirementStatus = "unknown"

    automation: AutomationLevel = "unknown"

    estimate: TimeEstimate = Field(
        default_factory=TimeEstimate
    )

    evidence: list[AssessmentEvidence] = Field(
        default_factory=list
    )


class EngineeringEffort(BaseModel):
    """
    Engineering effort is different from
    elapsed provider approval time.
    """

    total_estimate: TimeEstimate = Field(
        default_factory=TimeEstimate
    )

    tasks: list[EngineeringTask] = Field(
        default_factory=list
    )

    prerequisites: list[str] = Field(
        default_factory=list
    )

    assumptions: list[str] = Field(
        default_factory=list
    )

    exclusions: list[str] = Field(
        default_factory=list
    )

    explanation: str = (
        "Engineering effort has not been assessed."
    )


# ==========================================
# AGENT CAPABILITIES
# ==========================================

class AgentCapability(BaseModel):
    """
    Describes an action an AI agent may
    perform during integration setup.
    """

    action: str

    automation: AutomationLevel = "unknown"

    description: str

    prerequisites: list[str] = Field(
        default_factory=list
    )

    restrictions: list[str] = Field(
        default_factory=list
    )

    evidence: list[AssessmentEvidence] = Field(
        default_factory=list
    )


class AgentAssessment(BaseModel):

    capabilities: list[AgentCapability] = Field(
        default_factory=list
    )

    human_actions: list[str] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(
        default_factory=list
    )

    summary: str = (
        "Agent capabilities require assessment."
    )


# ==========================================
# GUIDE METADATA
# ==========================================

class GuideMetadata(BaseModel):
    """
    Tracks the provenance and review status
    of a persisted integration guide.
    """

    provider: str

    display_name: str

    category: str

    origin: GuideOrigin = "prebuilt"

    schema_version: str = "1.0"

    review_status: ReviewStatus = "generated"

    generated_at: str

    last_reviewed_at: str | None = None

    reviewed_by: str | None = None

    source_count: int = Field(
        default=0,
        ge=0,
    )

    model: str | None = None

    testing_status: str = (
        "Documentation research only. "
        "No real OAuth installation or "
        "provider approval tested."
    )

    @model_validator(mode="after")
    def validate_review(self):

        if self.review_status == "human_reviewed":

            if (
                not self.last_reviewed_at
                or not self.reviewed_by
            ):
                raise ValueError(
                    "Human-reviewed guides require "
                    "a review date and reviewer."
                )

        return self


# ==========================================
# COMPLETE INTEGRATION ASSESSMENT
# ==========================================

class IntegrationAssessment(BaseModel):
    """
    Quality assessment added to the
    existing LangGraph research report.
    """

    provider: str

    difficulty: DifficultyAssessment

    engineering_effort: EngineeringEffort

    approval: ApprovalAssessment

    agent_access: AgentAssessment

    limitations: list[str] = Field(
        default_factory=list
    )

    generated_at: str


# ==========================================
# PERSISTED GUIDE
# ==========================================

class PrebuiltGuide(BaseModel):
    """
    Stores the original research report
    together with the quality assessment.
    """

    metadata: GuideMetadata

    report: dict

    assessment: IntegrationAssessment


# ==========================================
# EVALUATION TEST CASE
# ==========================================

class EvaluationCase(BaseModel):
    """
    A reference test question with explicit
    expected and forbidden answer properties.
    """

    id: str

    provider: str

    question: str

    category: str

    expected_answer: str

    required_terms: list[str] = Field(
        default_factory=list
    )

    forbidden_terms: list[str] = Field(
        default_factory=list
    )

    expected_statuses: list[str] = Field(
        default_factory=list
    )

    source_urls: list[str] = Field(
        default_factory=list
    )

    require_supported_claims: bool = True

    expect_abstention: bool = False

    notes: str = ""


# ==========================================
# EVALUATION RESULT
# ==========================================

class EvaluationResult(BaseModel):

    case_id: str

    provider: str

    question: str

    category: str

    status: EvaluationStatus

    expected_answer: str

    actual_answer: str = ""

    report_status: str | None = None

    checks: dict[str, bool] = Field(
        default_factory=dict
    )

    failure_reasons: list[str] = Field(
        default_factory=list
    )

    source_urls: list[str] = Field(
        default_factory=list
    )

    supported_claims: int = Field(
        default=0,
        ge=0,
    )

    total_claims: int = Field(
        default=0,
        ge=0,
    )

    support_rate: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    latency_seconds: float = Field(
        default=0,
        ge=0,
    )

    error: str | None = None


# ==========================================
# EVALUATION SUMMARY
# ==========================================

class EvaluationSummary(BaseModel):

    total_cases: int = Field(ge=0)

    passed: int = Field(ge=0)

    failed: int = Field(ge=0)

    skipped: int = Field(ge=0)

    errors: int = Field(ge=0)

    pass_rate: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    average_latency_seconds: float = Field(
        default=0,
        ge=0,
    )

    results: list[EvaluationResult] = Field(
        default_factory=list
    )

    generated_at: str

    methodology: str = (
        "Reference-answer checks and deterministic "
        "validation. Pass rate measures performance "
        "on the selected evaluation cases, not "
        "general factual accuracy."
    )
