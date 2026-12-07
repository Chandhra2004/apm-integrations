
from openai import OpenAI
from app.config import (
    NVIDIA_API_KEY,
    NVIDIA_BASE_URL,
    NVIDIA_MODEL
)

def get_nemotron_client():
    if not NVIDIA_API_KEY:
        raise RuntimeError(
            "NVIDIA_API_KEY is missing. Add it to backend/.env"
        )

    return OpenAI(
        base_url=NVIDIA_BASE_URL,
        api_key=NVIDIA_API_KEY,
        timeout=60.0
    )

def ask_nemotron(prompt: str) -> str:
    client = get_nemotron_client()

    response = client.chat.completions.create(
        model=NVIDIA_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an assistant for OAuth integration research. "
                    "Do not invent technical requirements or approval timelines. "
                    "If information is not supplied, say that it is unknown."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.3,
        max_tokens=1000,
        stream=False
    )

    return response.choices[0].message.content or ""