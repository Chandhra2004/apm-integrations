
from typing import Literal

from pydantic import BaseModel, Field


Category = Literal[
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
    "approval_timeline"
]


VerificationStatus = Literal[
    "SUPPORTED",
    "PARTIALLY_SUPPORTED",
    "UNVERIFIED",
    "CONTRADICTED"
]


class EvidenceReference(BaseModel):
    source_id: str
    quote: str = Field(min_length=15, max_length=700)


class Claim(BaseModel):
    category: Category
    statement: str
    evidence: list[EvidenceReference] = Field(
        default_factory=list
    )


class ResearchDraft(BaseModel):
    provider: str

    claims: list[Claim] = Field(
        default_factory=list,
        max_length=24
    )

    unanswered_questions: list[str] = Field(
        default_factory=list
    )


class VerificationDecision(BaseModel):
    status: VerificationStatus
    reason: str


class VerifiedClaim(Claim):
    status: VerificationStatus
    reason: str


class VerificationBatch(BaseModel):
    decisions: list[VerificationDecision]


class IntegrationReport(BaseModel):
    provider: str
    question: str

    status: Literal[
        "completed",
        "partial",
        "insufficient_evidence",
        "source_confirmation_required",
        "failed"
    ]

    difficulty: Literal[
        "Easy",
        "Moderate",
        "Hard",
        "Unknown"
    ] = "Unknown"

    setup_estimate: str = "Unknown"
    approval_estimate: str = "Unknown"

    claims: list[VerifiedClaim] = Field(
        default_factory=list
    )

    sources: list[dict] = Field(
        default_factory=list
    )

    unconfirmed_candidates: list[dict] = Field(
        default_factory=list
    )

    unanswered_questions: list[str] = Field(
        default_factory=list
    )

    errors: list[str] = Field(
        default_factory=list
    )

    verification_summary: dict = Field(
        default_factory=dict
    )

    workflow_trace: list[str] = Field(
        default_factory=list
    )

    generated_at: str

    testing_status: str = (
        "Documentation research only. "
        "No real OAuth installation or provider approval tested."
    )
