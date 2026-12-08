
import os
import logging
from time import perf_counter

import httpx

from app.core.config import (
    LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_MODEL,
    OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL,
)

logger = logging.getLogger(__name__)


def llm_reply_mode() -> str:
    """How much of the customer-facing TEXT the language model may write.

    data   (default) answers come straight from the database; the model is used only to
                     understand the question (intent classification). Safest for small local models,
                     which invent facts and write broken Arabic.
    polish           the model may reword a database-built answer; the rewrite is discarded unless
                     every number and name is intact.
    full             the model writes the answer from verified facts (needs a strong model).
    """
    mode = os.getenv("LLM_REPLY_MODE", "data").strip().lower()
    return mode if mode in {"data", "polish", "full"} else "data"


async def generate_response(
    prompt: str,
    system_message: str | None = None,
    response_format: str | dict | None = None,
    max_tokens: int | None = None,
    timeout_seconds: float | None = None,
    temperature: float = 0,
    purpose: str = "unspecified",
) -> str:
    """Call the configured LLM.

    max_tokens / timeout_seconds let each caller size its own budget. A JSON answer in
    Arabic costs roughly 2-3 tokens per word, so a shared 384-token cap truncated the
    JSON mid-string and every reply fell back to the robotic database template, while
    the tiny intent-classifier call was paying for the same large budget.
    """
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
    if provider == "openai":
        if not OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        model = OPENAI_MODEL
        endpoint = f"{OPENAI_BASE_URL}/chat/completions"
        headers = {"Authorization": f"Bearer {OPENAI_API_KEY}"}
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens or int(os.getenv("LLM_MAX_TOKENS", "700")),
        }
        if response_format is not None:
            payload["response_format"] = {"type": "json_object"}
    elif provider == "ollama":
        model = OLLAMA_MODEL
        endpoint = f"{OLLAMA_BASE_URL}/api/chat"
        headers = {}
        payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens or int(os.getenv("LLM_MAX_TOKENS", "700")),
        },
        }

        if response_format is not None:
            payload["format"] = response_format
    else:
        raise RuntimeError("LLM_PROVIDER must be 'ollama' or 'openai'.")

    # The request can make a classifier call plus a response call and one
    # validation repair. Keep the default below the browser's 90s deadline so
    # slow local inference degrades to the grounded database fallback promptly.
    timeout = httpx.Timeout(float(timeout_seconds or os.getenv("LLM_TIMEOUT_SECONDS", "30")))
    started = perf_counter()
    status = "error"
    error_type = "none"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(endpoint, json=payload, headers=headers)
            response.raise_for_status()
            result = response.json()

        content = (result.get("choices", [{}])[0].get("message", {}).get("content")
                   if provider == "openai" else result.get("message", {}).get("content"))
        if not isinstance(content, str) or not content.strip():
            raise ValueError("The language model returned no content.")
        status = "success"
        return content.strip()
    except httpx.TimeoutException as error:
        status = "timeout"
        error_type = type(error).__name__
        raise
    except Exception as error:
        error_type = type(error).__name__
        raise
    finally:
        logger.info(
            "llm_call_complete purpose=%s provider=%s model=%s status=%s error_type=%s duration_ms=%.1f",
            purpose, provider, model, status, error_type, (perf_counter() - started) * 1000,
        )
