import re
import unicodedata

from copy import deepcopy


MIN_QUOTE_LENGTH = 15

TRANSLATION = str.maketrans({
    "\u00a0": " ",
    "\u202f": " ",
    "\u200b": "",
    "\ufeff": "",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
})


def normalize_text(value: str) -> str:
    """
    Normalize formatting without changing technical meaning.

    Do not lowercase URLs, scopes or identifiers.
    Do not remove arbitrary punctuation.
    """

    if not isinstance(value, str):
        return ""

    value = unicodedata.normalize("NFC", value)

    value = value.translate(TRANSLATION)

    value = re.sub(r"\s+", " ", value)

    # Handle spaces introduced around sentence punctuation.
    # Preserve punctuation inside URLs and identifiers.
    value = re.sub(
        r"\s+([,.;!?])(?=\s|$)",
        r"\1",
        value,
    )

    return value.strip()


def source_content(source: dict) -> str:

    return (
        source.get("content")
        or source.get("evidence")
        or ""
    )


def source_url(source: dict) -> str:

    return (
        source.get("source_url")
        or source.get("url")
        or ""
    )


def make_source_map(sources: list[dict]) -> dict:

    result = {}

    for source in sources:

        source_id = source.get("source_id")

        if not source_id:
            continue

        if source_id in result:
            raise ValueError(
                f"Duplicate source ID: {source_id}"
            )

        result[source_id] = source

    return result


def quote_matches(
    quote: str,
    source: dict,
) -> bool:

    normalized_quote = normalize_text(quote)

    if len(normalized_quote) < MIN_QUOTE_LENGTH:
        return False

    return normalized_quote in normalize_text(
        source_content(source)
    )


def resolve_reference(
    reference: dict,
    source_map: dict,
    allow_repair: bool = True,
) -> tuple[dict | None, str]:

    source_id = reference.get("source_id")

    quote = reference.get("quote", "")

    if len(normalize_text(quote)) < MIN_QUOTE_LENGTH:
        return None, "Quotation is missing or too short."

    original_source = source_map.get(source_id)

    if original_source and quote_matches(
        quote,
        original_source,
    ):

        return {
            "source_id": source_id,
            "quote": quote,
        }, "Original citation validated."

    if not allow_repair:

        return None, (
            "Quotation not found in the cited source."
        )

    matches = [
        candidate_id
        for candidate_id, source in source_map.items()
        if quote_matches(quote, source)
    ]

    if len(matches) == 1:

        corrected_id = matches[0]

        return {
            "source_id": corrected_id,
            "quote": quote,
        }, (
            f"Citation repaired: "
            f"{source_id} -> {corrected_id}"
        )

    if not matches:

        return None, (
            "Quotation not found in retrieved evidence."
        )

    return None, (
        "Quotation matches multiple sources; "
        "citation repair is ambiguous."
    )


def repair_claim_evidence(
    claim: dict,
    source_map: dict,
) -> tuple[dict, bool, list[str]]:

    corrected = deepcopy(claim)

    references = claim.get("evidence", [])

    if not references:

        return corrected, False, [
            "Claim has no evidence references."
        ]

    repaired = []

    messages = []

    all_valid = True

    for reference in references:

        result, reason = resolve_reference(
            reference,
            source_map,
            allow_repair=True,
        )

        messages.append(reason)

        if result is None:

            all_valid = False

        else:

            repaired.append(result)

    # Never silently remove an invalid reference
    # to make a claim pass verification.
    if all_valid:

        corrected["evidence"] = repaired

    return corrected, all_valid, messages


def validate_claim_evidence(
    claim: dict,
    source_map: dict,
) -> tuple[bool, str]:
    """
    Strict validation used by publication and evaluation.

    No automatic repair at this stage.
    """

    references = claim.get("evidence", [])

    if not references:

        return False, "No evidence references."

    for reference in references:

        result, reason = resolve_reference(
            reference,
            source_map,
            allow_repair=False,
        )

        if result is None:

            return False, reason

    return True, "All evidence quotations validated."