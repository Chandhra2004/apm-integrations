
from openai import OpenAI
from app.config import (
    NVIDIA_API_KEY,
    NVIDIA_BASE_URL,
    NVIDIA_MODEL
)


def main():
    client = OpenAI(
        base_url=NVIDIA_BASE_URL,
        api_key=NVIDIA_API_KEY,
        timeout=120.0
    )
    print("Model:", NVIDIA_MODEL)
    print("Base URL:", NVIDIA_BASE_URL)
    try:
        response = client.chat.completions.create(
            model=NVIDIA_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": "What is OAuth 2.0? Answer in one sentence."
                }
            ],
            temperature=0.2,
            max_tokens=8192,
            stream=False
        )
        choice = response.choices[0]
        message = choice.message
        print("\n========== DEBUG ==========")
        print("Finish reason:", choice.finish_reason)
        print("Usage:", response.usage)
        print("Content:", repr(message.content))
        print(
            "Reasoning length:",
            len(getattr(message, "reasoning_content", None) or "")
        )
        print("\n========== RAW RESPONSE ==========")
        print(response.model_dump_json(indent=2))
    except Exception as exc:
        print("Error type:", type(exc).__name__)
        print("Error:", str(exc))


if __name__ == '__main__':
    main()
