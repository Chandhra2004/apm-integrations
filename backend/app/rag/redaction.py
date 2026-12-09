"""Remove token-shaped examples from documentation before indexing it."""

import re


TOKEN_PATTERN = re.compile(
    r"\b(?:xox[bapors]-[A-Za-z0-9-]{10,}|xapp-[A-Za-z0-9-]{10,}|sl\.[A-Za-z0-9_-]{35,})"
)


def redact_provider_tokens(text: str) -> str:
    return TOKEN_PATTERN.sub("[REDACTED_TOKEN]", text)
