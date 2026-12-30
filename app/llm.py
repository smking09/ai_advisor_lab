"""Reusable standalone model-call module for PoC V0.1 (Page 04)."""

import os
from time import perf_counter

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

DEFAULT_INSTRUCTIONS = (
    "You are a general business information assistant. "
    "Distinguish facts from assumptions and acknowledge uncertainty. "
    "Do not present unverified legal or tax requirements as facts."
)


def generate(question: str, instructions: str = DEFAULT_INSTRUCTIONS, *, client=None) -> dict:
    """Send a standalone Responses API request and return text with usage and latency."""
    question = question.strip()
    if not question:
        raise ValueError("Enter a question.")

    effective_instructions = instructions if instructions is not None else DEFAULT_INSTRUCTIONS
    if len(question) > 8000 or len(effective_instructions) > 4000:
        raise ValueError("Input exceeds the lab limit.")

    model = os.getenv("AI_DEFAULT_MODEL", "").strip()
    if not model:
        raise ValueError("Set AI_DEFAULT_MODEL in .env.")

    if client is None:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        base_url = os.getenv("OPENAI_BASE_URL", "").strip()
        if not api_key and not base_url:
            raise ValueError("Configure authorized API credentials.")
        client_kwargs = {
            "timeout": float(os.getenv("AI_REQUEST_TIMEOUT", "60")),
            "max_retries": 0,
        }
        if base_url:
            client_kwargs["base_url"] = base_url
            client_kwargs["api_key"] = api_key or "ollama"
        client = OpenAI(**client_kwargs)

    started = perf_counter()
    response = client.responses.create(
        model=model,
        instructions=effective_instructions or DEFAULT_INSTRUCTIONS,
        input=question,
        max_output_tokens=int(os.getenv("AI_MAX_OUTPUT_TOKENS", "1200")),
        store=False,
    )
    elapsed = round(perf_counter() - started, 3)

    usage = getattr(response, "usage", None)
    return {
        "text": response.output_text or "",
        "status": getattr(response, "status", None),
        "model": getattr(response, "model", None) or model,
        "input_tokens": getattr(usage, "input_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
        "latency_seconds": elapsed,
    }
