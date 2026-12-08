import re

from app.rag.retriever import retrieve_documents


CATEGORY_QUERIES = {

    "app_registration": (
        "Register create configure OAuth application "
        "developer console client ID client secret"
    ),

    "oauth_flow": (
        "OAuth authorization code flow authorization "
        "endpoint token endpoint exchange access token"
    ),

    "redirect_uri": (
        "OAuth redirect URI callback URL registration "
        "matching validation requirements"
    ),

    "permissions": (
        "OAuth permission scopes scope parameter "
        "API access restricted sensitive delegated "
        "application permissions least privilege"
    ),

    "approval": (
        "OAuth app approval administrator consent "
        "provider verification app review distribution "
        "marketplace publication requirements"
    ),

    "security": (
        "OAuth security state CSRF PKCE client secret "
        "refresh token rotation expiration revocation"
    ),

    "agent_capabilities": (
        "OAuth access token authorized API requests "
        "programmatic operations permission limitations"
    ),

    "human_intervention": (
        "OAuth user consent administrator approval "
        "manual application configuration authorization"
    ),

    "limitations": (
        "OAuth restrictions limitations unsupported "
        "permissions account access requirements"
    ),

    "setup_effort": (
        "OAuth application setup configuration "
        "implementation steps developer prerequisites"
    ),

    "approval_timeline": (
        "OAuth app verification review approval "
        "processing time business days weeks"
    ),
}


CATEGORY_TERMS = {

    "app_registration": [
        "register",
        "create an app",
        "create an application",
        "client id",
        "client secret",
        "developer console",
    ],

    "oauth_flow": [
        "authorization code",
        "authorize",
        "token endpoint",
        "access token",
        "grant_type",
    ],

    "redirect_uri": [
        "redirect_uri",
        "redirect uri",
        "callback",
        "redirect url",
    ],

    "permissions": [
        "scope",
        "scopes",
        "permission",
        "permissions",
        "restricted",
        "sensitive",
        "least privilege",
    ],

    "approval": [
        "approval",
        "administrator",
        "consent",
        "verification",
        "review",
        "marketplace",
    ],

    "security": [
        "pkce",
        "csrf",
        "state",
        "refresh token",
        "rotation",
        "revocation",
        "expiration",
    ],

    "agent_capabilities": [
        "api request",
        "access token",
        "authorization header",
        "bearer",
        "permissions",
    ],

    "human_intervention": [
        "user consent",
        "administrator",
        "sign in",
        "authorize",
        "approval",
    ],

    "limitations": [
        "restriction",
        "limitation",
        "not supported",
        "only",
        "cannot",
    ],

    "setup_effort": [
        "setup",
        "configure",
        "register",
        "prerequisite",
    ],

    "approval_timeline": [
        "review",
        "verification",
        "approval",
        "business days",
        "weeks",
        "processing time",
    ],
}


NOISE_TERMS = [
    "all rights reserved",
    "creative commons attribution",
    "copyright notice",
    "privacy policy",
    "terms of service",
    "language prerequisites",
    "send feedback",
    "was this helpful",
    "last updated",
    "client libraries",
]


def category_relevance(
    content: str,
    category: str,
) -> float:

    content = content.casefold()

    terms = CATEGORY_TERMS.get(
        category,
        [],
    )

    matches = sum(
        bool(
            re.search(
                r"(?<!\w)"
                + re.escape(term)
                + r"(?!\w)",
                content,
            )
        )
        for term in terms
    )

    if not terms:
        return 0.0

    return matches / len(terms)


def noise_score(content: str) -> float:

    content = content.casefold()

    return min(
        1.0,
        sum(
            term in content
            for term in NOISE_TERMS
        ) * 0.15,
    )


def retrieve_category(
    provider: str,
    category: str,
    top_k: int = 4,
    exclude_ids: set | None = None,
) -> list[dict]:

    if category not in CATEGORY_QUERIES:

        raise ValueError(
            f"Unknown category: {category}"
        )

    if not 1 <= top_k <= 10:

        raise ValueError("Invalid top_k.")

    exclude_ids = exclude_ids or set()

    query = (
        f"{provider} "
        f"{CATEGORY_QUERIES[category]}"
    )

    candidates = retrieve_documents(
        provider=provider,
        query=query,
        top_k=20,
    )

    ranked = []

    for item in candidates:

        if item.get("id") in exclude_ids:
            continue

        content = item.get("content", "")

        relevance = category_relevance(
            content,
            category,
        )

        if relevance == 0:
            continue

        score = (
            float(item.get("score", 0))
            + 0.30 * relevance
            - 0.20 * noise_score(content)
        )

        ranked.append({
            **item,
            "category_relevance": relevance,
            "ranking_score": round(score, 4),
        })

    ranked.sort(
        key=lambda item: item["ranking_score"],
        reverse=True,
    )

    selected = []

    source_counts = {}

    for item in ranked:

        url = item.get("source_url", "")

        # Prefer evidence from multiple documentation
        # pages when relevant pages are available.

        if source_counts.get(url, 0) >= 2:
            continue

        selected.append(item)

        source_counts[url] = (
            source_counts.get(url, 0) + 1
        )

        if len(selected) >= top_k:
            break

    # If one official page contains all the evidence,
    # allow additional chunks from that page.

    selected_ids = {
        item.get("id")
        for item in selected
    }

    for item in ranked:

        if len(selected) >= top_k:
            break

        if item.get("id") not in selected_ids:

            selected.append(item)

            selected_ids.add(item.get("id"))

    return selected