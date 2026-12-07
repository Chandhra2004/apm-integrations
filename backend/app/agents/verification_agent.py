
import json
import re

from app.llm import ask_json
from app.agents.schemas import VerificationBatch
from app.agents.prompts import VERIFICATION_SYSTEM_PROMPT
import unicodedata


def normalize_text(text: str) -> str:

    text = unicodedata.normalize("NFC", text)

    text = text.replace("\u200b", "")

    text = re.sub(r"\s+", " ", text).strip()

    text = re.sub(
        r"\s+([.,;!?])(?=\s|$)",
        r"\1",
        text
    )

    return text



def validate_claim_evidence(
    claim: dict,
    evidence_map: dict
) -> tuple[bool, str]:

    references = claim.get("evidence", [])

    if not references:
        return False, "No evidence references supplied."

    for reference in references:

        source_id = reference.get("source_id", "")
        quote = reference.get("quote", "")

        source = evidence_map.get(source_id)

        if not source:
            return False, (
                f"Unknown citation: {source_id}"
            )

        normalized_quote = normalize_text(quote)

        if len(normalized_quote) < 15:
            return False, "Evidence quote is too short."

        if normalized_quote not in normalize_text(
            source["content"]
        ):
            return False, (
                f"Quote does not match source {source_id}."
            )

    return True, "Citation and quote checks passed."


def verify_claims(
    claims: list[dict],
    evidence: list[dict]
) -> list[dict]:

    evidence_map = {
        item["source_id"]: item
        for item in evidence
    }

    verified = []
    pending = []

    for claim in claims:

        valid, reason = validate_claim_evidence(
            claim,
            evidence_map
        )

        if not valid:
            verified.append({
                **claim,
                "status": "UNVERIFIED",
                "reason": reason
            })
            continue

        pending.append(claim)

    if not pending:
        return verified

    # Process claims in batches to control context size.
    batch_size = 3

    for start in range(0, len(pending), batch_size):

        batch = pending[start:start + batch_size]

        payload = []

        for claim in batch:

            supporting_sources = [
                evidence_map[ref["source_id"]]
                for ref in claim["evidence"]
            ]

            payload.append({
                "claim": claim,
                "source_context": supporting_sources
            })

        try:
            result = ask_json(
                prompt=json.dumps(
                    payload,
                    ensure_ascii=False
                ),
                system_prompt=VERIFICATION_SYSTEM_PROMPT,
                schema=VerificationBatch,
                max_tokens=8192
            )

            decisions = result["decisions"]

            if len(decisions) != len(batch):
                raise ValueError(
                    "Verification decision count mismatch"
                )

            for claim, decision in zip(batch, decisions):
                verified.append({
                    **claim,
                    "status": decision["status"],
                    "reason": decision["reason"]
                })

        except Exception:
            for claim in batch:
                verified.append({
                    **claim,
                    "status": "UNVERIFIED",
                    "reason": (
                        "Semantic verification could not "
                        "be completed."
                    )
                })

    return verified
