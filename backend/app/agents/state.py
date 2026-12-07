
from typing import TypedDict


class ResearchState(TypedDict, total=False):

    provider: str
    question: str

    force_refresh: bool

    indexed_chunks: int

    discovered_sources: list[dict]

    unconfirmed_candidates: list[dict]

    evidence: list[dict]

    draft: dict

    verified_claims: list[dict]

    report: dict

    errors: list[str]

    trace: list[str]
