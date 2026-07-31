"""
Raw HTTP to Ollama's /api/generate, never langchain-ollama -- no
tool-calling needed here (unlike langgraph-agent, the only other portfolio
project using Ollama), just structured extraction, and the raw call is
simpler and already verified working.

Ollama's `format` JSON-schema constraint is a strong hint, not a
guarantee, on a local model -- always independently jsonschema.validate()
the result rather than trusting it blindly. /api/generate is stateless
per call (no chat history), so a corrective retry has to rebuild the
*original* prompt with the error appended each time, not chain messages.
"""
import json

import jsonschema
import requests

from steward.config import ollama_base_url, ollama_model
from steward.models import GenerationResult

MAX_JSON_RETRIES = 3
REQUEST_TIMEOUT_SECONDS = 120


def _corrective_prompt(original_prompt: str, error: str) -> str:
    return (
        f"{original_prompt}\n\n"
        f"Your previous response failed validation with this error: {error}\n"
        f"Return ONLY valid JSON matching the required schema. No other text."
    )


def generate(prompt: str, schema: dict, model: str | None = None) -> GenerationResult:
    model = model or ollama_model()
    current_prompt = prompt
    last_error = None

    for attempt in range(1, MAX_JSON_RETRIES + 1):
        try:
            response = requests.post(
                f"{ollama_base_url()}/api/generate",
                json={
                    "model": model, "prompt": current_prompt, "format": schema, "stream": False,
                    # temperature=0: this is a classification/extraction task, not creative
                    # generation -- deterministic output is the right default, not a tuning hack.
                    "options": {"temperature": 0},
                },
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            raw_text = response.json()["response"]
        except requests.RequestException as e:
            last_error = f"HTTP request failed: {e}"
            current_prompt = _corrective_prompt(prompt, last_error)
            continue

        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as e:
            last_error = f"Response was not valid JSON: {e}. Raw response: {raw_text[:300]}"
            current_prompt = _corrective_prompt(prompt, last_error)
            continue

        try:
            jsonschema.validate(instance=data, schema=schema)
        except jsonschema.ValidationError as e:
            last_error = f"Response did not match required schema: {e.message}"
            current_prompt = _corrective_prompt(prompt, last_error)
            continue

        return GenerationResult(success=True, data=data, attempts=attempt)

    return GenerationResult(success=False, error=last_error, attempts=MAX_JSON_RETRIES)
