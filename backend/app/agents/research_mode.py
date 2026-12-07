
def is_full_guide(question: str) -> bool:

    question = question.lower().strip()

    guide_keywords = (
        "complete oauth",
        "complete integration",
        "full guide",
        "comprehensive guide",
        "integration guide",
        "complete guide",
        "end-to-end",
        "everything about"
    )

    return any(
        keyword in question
        for keyword in guide_keywords
    )
