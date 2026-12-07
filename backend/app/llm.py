
import json
import re
import logging

from openai import OpenAI

from app.config import (
    NVIDIA_API_KEY,
    NVIDIA_BASE_URL,
    NVIDIA_MODEL
)


logger = logging.getLogger(__name__)


def get_nemotron_client():

    if not NVIDIA_API_KEY:
        raise RuntimeError("NVIDIA_API_KEY is missing")

    return OpenAI(
        base_url=NVIDIA_BASE_URL,
        api_key=NVIDIA_API_KEY,
        timeout=120.0,
        max_retries=1
    )


def ask_nemotron(
    prompt: str,
    system_prompt: str | None = None,
    max_tokens: int = 8192
) -> str:

    import sys

    client = get_nemotron_client()

    
    response = client.chat.completions.create(
        model=NVIDIA_MODEL,
        messages=[
            {
                "role": "system",
                "content": system_prompt or (
                    "You are an evidence-grounded OAuth "
                    "integration research assistant. "
                    "Never invent technical requirements."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.1,
        max_tokens=max_tokens,
        extra_body={
            "chat_template_kwargs": {
                "enable_thinking": False
            }
        },
        stream=False
    )


    if not response.choices:
        raise ValueError("No model choices returned")

    choice = response.choices[0]
    message = choice.message

    content = message.content or ""

    reasoning = (
        getattr(message, "reasoning_content", None)
        or getattr(message, "reasoning", None)
        or ""
    )

    print(
        "\n========== NEMOTRON DEBUG ==========",
        file=sys.stderr
    )

    print("Model:", NVIDIA_MODEL, file=sys.stderr)
    print("Max tokens:", max_tokens, file=sys.stderr)
    print("Finish reason:", choice.finish_reason, file=sys.stderr)
    print("Token usage:", response.usage, file=sys.stderr)
    print("Content length:", len(content), file=sys.stderr)
    print("Reasoning length:", len(reasoning), file=sys.stderr)

    print(
        "====================================\n",
        file=sys.stderr
    )

    if choice.finish_reason == "length":
        raise ValueError(
            f"Model output truncated. "
            f"Token budget: {max_tokens}. "
            f"Content length: {len(content)}. "
            f"Reasoning length: {len(reasoning)}."
        )

    if not content.strip():
        raise ValueError(
            f"Empty model response. "
            f"Finish reason: {choice.finish_reason}. "
            f"Reasoning length: {len(reasoning)}."
        )

    return content.strip()


def parse_json_response(text: str) -> dict:

    if not text or not text.strip():
        raise ValueError("Empty JSON response")

    text = re.sub(
        r"<think>.*?</think>",
        "",
        text,
        flags=re.DOTALL
    ).strip()

    fenced = re.search(
        r"```(?:json)?\s*(.*?)```",
        text,
        flags=re.DOTALL | re.IGNORECASE
    )

    if fenced:
        text = fenced.group(1).strip()

    try:
        result = json.loads(text)

    except json.JSONDecodeError:

        start = text.find("{")

        if start == -1:
            raise ValueError("Model did not return JSON")

        result, _ = json.JSONDecoder().raw_decode(
            text[start:]
        )

    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")

    return result


def ask_json(
    prompt: str,
    system_prompt: str,
    schema,
    max_tokens: int = 8192
) -> dict:

    import sys

    schema_text = json.dumps(
        schema.model_json_schema(),
        ensure_ascii=False,
        separators=(",", ":")
    )

    full_prompt = (
        prompt
        + "\n\nReturn ONLY a valid JSON object."
        + "\nDo not include markdown or explanations."
        + "\nRequired JSON schema:\n"
        + schema_text
    )

    last_error = None
    max_attempts = 2

    for attempt in range(max_attempts):

        print(
            f"[NEMOTRON] JSON generation attempt "
            f"{attempt + 1}/{max_attempts}",
            file=sys.stderr
        )

        try:

            response = ask_nemotron(
                prompt=full_prompt,
                system_prompt=system_prompt,
                max_tokens=max_tokens
            )

            parsed = parse_json_response(response)

            validated = schema.model_validate(parsed)

            print(
                "[NEMOTRON] JSON validation successful",
                file=sys.stderr
            )

            return validated.model_dump()

        except (ValueError, TypeError) as exc:

            last_error = exc

            logger.warning(
                "JSON generation attempt %s failed: %s",
                attempt + 1,
                str(exc)
            )

            full_prompt = (
                prompt
                + "\n\nGenerate a concise JSON response."
                + "\nUse only relevant evidence."
                + "\nKeep claims short and factual."
                + "\nReturn only valid JSON."
                + "\nDo not include markdown."
                + "\nRequired JSON schema:\n"
                + schema_text
            )

    raise ValueError(
        "Unable to generate valid structured output "
        f"after {max_attempts} attempts. "
        f"Last error: {last_error}"
    ) from last_error
