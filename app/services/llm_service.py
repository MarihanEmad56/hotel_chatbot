
import os
import logging
from time import perf_counter

import httpx

from app.core.config import (
    LLM_PROVIDER,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
)

logger = logging.getLogger(__name__)


def get_llm_temperature() -> float:
    """Return a configurable, safely bounded response temperature."""
    try:
        temperature = float(os.getenv("LLM_TEMPERATURE", "0.65"))
    except (TypeError, ValueError):
        temperature = 0.65

    return max(0.0, min(1.0, temperature))


async def generate_response(
    prompt: str,
    system_message: str | None = None,
    response_format: str | dict | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    messages = []

    if system_message:
        messages.append({
            "role": "system",
            "content": system_message,
        })

    messages.append({
        "role": "user",
        "content": prompt,
    })

    provider = LLM_PROVIDER
    temperature = get_llm_temperature() if temperature is None else max(0.0, min(1.0, temperature))
    max_tokens = max_tokens or int(os.getenv("LLM_MAX_TOKENS", "384"))

    if provider == "openai":
        if not OPENAI_API_KEY:
            raise RuntimeError(
                "OPENAI_API_KEY is required when LLM_PROVIDER=openai"
            )

        model = OPENAI_MODEL
        endpoint = f"{OPENAI_BASE_URL}/chat/completions"
        headers = {"Authorization": f"Bearer {OPENAI_API_KEY}"}

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if response_format is not None:
            payload["response_format"] = {"type": "json_object"}

    elif provider == "ollama":
        model = OLLAMA_MODEL
        endpoint = f"{OLLAMA_BASE_URL}/api/chat"
        headers = {}

        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

        if response_format is not None:
            payload["format"] = response_format

    else:
        raise RuntimeError(
            "LLM_PROVIDER must be 'ollama' or 'openai'."
        )

    timeout = httpx.Timeout(
        float(os.getenv("LLM_TIMEOUT_SECONDS", "22"))
    )

    started = perf_counter()

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            endpoint,
            json=payload,
            headers=headers,
        )
        response.raise_for_status()
        result = response.json()

    elapsed = (perf_counter() - started) * 1000

    logger.info(
        "llm_request_complete provider=%s model=%s "
        "temperature=%.2f duration_ms=%.1f",
        provider,
        model,
        temperature,
        elapsed,
    )

    content = (
        result.get("choices", [{}])[0].get("message", {}).get("content")
        if provider == "openai"
        else result.get("message", {}).get("content")
    )

    if not isinstance(content, str) or not content.strip():
        raise ValueError("The language model returned no content.")

    return content.strip()
