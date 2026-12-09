"""Turn supported live research into the same walkthrough used by the library."""

import re

from app.quality.assessment import difficulty_rating, get_supported_claims, get_source_map


WALKTHROUGH_TOPICS = (
    ("app_registration", "Register the OAuth app", "Find the provider’s app registration page and account prerequisites."),
    ("redirect_uri", "Configure the callback", "Confirm accepted redirect URLs and how the callback must match."),
    ("permissions", "Choose the OAuth scopes", "Find the minimum scopes for the API operation you need."),
    ("oauth_flow", "Connect an account", "Confirm the authorization endpoint, token endpoint, and grant type."),
    ("security", "Secure the connection", "Check credential storage, token expiry, and renewal requirements."),
    ("approval", "Confirm the approval path", "Check when user consent, an administrator, or provider review is required."),
)

# A supported statement can still land in the wrong model-assigned category.
# Keep unrelated facts in the research report and leave the setup task open.
STEP_TOPICS = {
    "redirect_uri": re.compile(r"\b(?:redirect|redirect_uri|callback)\b", re.IGNORECASE),
    "oauth_flow": re.compile(r"\b(?:authorization code|authorization endpoint|token endpoint|token exchange|grant type|exchange(?:s|d)? .{0,40}code|authorize URL)\b", re.IGNORECASE),
    "security": re.compile(r"\b(?:csrf|pkce|state parameter|client secret|credential|credentials|encrypt|encrypted|revocation|refresh token|token rotation|token expiry|token expiration|secure storage)\b", re.IGNORECASE),
}


def provisional_difficulty(assessment):
    """Bound the rating with the minimum and maximum scores for missing factors."""
    difficulty = (assessment or {}).get("difficulty", {})
    if difficulty.get("level") not in (None, "Unknown"):
        return difficulty["level"]

    factors = difficulty.get("factors", [])
    known = [factor["score"] for factor in factors if factor.get("score") is not None]
    if len(factors) != 6 or len(known) < 3:
        return "Unrated — too few factors verified"

    missing = len(factors) - len(known)
    minimum = difficulty_rating(sum(known) + missing)
    maximum = difficulty_rating(sum(known) + missing * 3)
    interval = minimum if minimum == maximum else f"{minimum}–{maximum}"
    return f"{interval} (provisional, {len(known)}/{len(factors)} factors)"


def add_live_walkthrough(report, assessment):
    """Use verified findings as steps and surface actionable gaps separately."""
    sources = get_source_map(report)
    verified = {}
    for claim in get_supported_claims(report):
        category = claim["category"]
        topic = STEP_TOPICS.get(category)
        if topic is None or topic.search(claim["statement"]):
            verified.setdefault(category, claim)

    steps = []
    next_checks = []
    for category, title, missing in WALKTHROUGH_TOPICS:
        claim = verified.get(category)
        if claim is None:
            next_checks.append(missing)
            continue

        source = sources[claim["evidence"][0]["source_id"]]
        steps.append({"title": title, "detail": claim["statement"], "url": source["source_url"]})

    report.update(
        implementation_steps=steps,
        next_checks=next_checks,
        difficulty=provisional_difficulty(assessment),
    )
    effort = (assessment or {}).get("engineering_effort", {}).get("total_estimate", {})
    if effort.get("minimum") is None and str(report.get("setup_estimate", "Unknown")).startswith("Unknown"):
        report["setup_estimate"] = "Estimate pending verified registration, OAuth flow, and scopes."

    approval = (assessment or {}).get("approval", {})
    review_times = [
        f"{label} — {timeline['description']}"
        for key, label in (
            ("workspace_admin_approval", "Workspace approval"),
            ("organization_admin_approval", "Organization approval"),
            ("provider_review", "Provider review"),
            ("marketplace_review", "Marketplace review"),
        )
        if (timeline := approval.get(key, {}).get("timeline", {})).get("basis") == "provider_documented"
    ]
    report["approval_estimate"] = " ".join(review_times) or "No approval wait verified. See the approval requirements and remaining checks."
