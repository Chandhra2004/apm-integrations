
import json

from app.llm import ask_json
from app.agents.schemas import ResearchDraft
from app.agents.prompts import RESEARCH_SYSTEM_PROMPT
from app.agents.research_mode import is_full_guide


def generate_research(
    provider: str,
    question: str,
    evidence: list[dict]
) -> dict:

    if not evidence:
        return {
            "provider": provider,
            "claims": [],
            "unanswered_questions": [
                "No official evidence was available."
            ]
        }

    full_guide = is_full_guide(question)

    max_claims = 18 if full_guide else 3

    payload = {
        "provider": provider,
        "question": question,
        "research_mode": (
            "full_guide" if full_guide else "focused"
        ),
        "max_claims": max_claims,
        "evidence": [
            {
                "source_id": item["source_id"],
                "title": item["title"],
                "url": item["source_url"],
                "content": item["content"]
            }
            for item in evidence
        ]
    }

    instructions = (
        "Generate a complete OAuth integration guide."
        if full_guide
        else (
            "Answer only the specific question. "
            "Do not generate unrelated OAuth information. "
            "Prefer one direct factual claim."
        )
    )

    draft = ask_json(
        prompt=json.dumps(payload, ensure_ascii=False),
        system_prompt=(
            RESEARCH_SYSTEM_PROMPT
            + "\n"
            + instructions
            + f"\nMaximum claims: {max_claims}."
        ),
        schema=ResearchDraft,
        max_tokens=8192 if full_guide else 2048
    )

    draft["provider"] = provider

    draft["claims"] = draft["claims"][:max_claims]

    return draft
