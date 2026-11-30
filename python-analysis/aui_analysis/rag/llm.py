"""LLM providers for the explainer, behind one small function type.

A provider takes (system prompt, user prompt, JSON schema) and returns the
model's JSON text, or None when the model declined or stopped early. Provider
failures are raised as LLMError with the HTTP status the API should return,
so the endpoint doesn't need to know which SDK is underneath.

Provider is picked from the environment: Claude if ANTHROPIC_API_KEY is set,
otherwise Gemini if GEMINI_API_KEY is set. Note: Gemini's free tier may use
prompts for model training - fine for demo repos, not for real customer code.
"""
from __future__ import annotations

import os
from typing import Callable

GenerateJson = Callable[[str, str, dict], "str | None"]

CLAUDE_MODEL = "claude-opus-5-5"
# Tried in order. Lite first: it answers in ~1-2s on the free tier while flash
# is often overloaded; flash is the fallback if lite is busy.
GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash")
GEMINI_TIMEOUT_MS = 15_000


class LLMError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def claude_generator(client=None) -> GenerateJson:
    import anthropic

    client = client or anthropic.Anthropic()

    def generate(system: str, prompt: str, schema: dict) -> str | None:
        try:
            response = client.beta.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as e:
            raise LLMError(503, "AI explanations are not configured on this server.") from e
        except anthropic.RateLimitError as e:
            raise LLMError(429, "Too many explanation requests - try again shortly.") from e
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            raise LLMError(502, "The AI service is unavailable right now.") from e

        if response.stop_reason != "end_turn":
            return None  # refusal, max_tokens, etc.
        return next((b.text for b in response.content if b.type == "text"), None)

    return generate


def gemini_generator(client=None) -> GenerateJson:
    import httpx
    from google import genai
    from google.genai import errors, types

    client = client or genai.Client()

    def generate(system: str, prompt: str, schema: dict) -> str | None:
        # The free tier regularly hangs when a model is overloaded, so every
        # attempt is time-boxed and an overloaded model falls through to the
        # next one instead of leaving the user on a spinner.
        for model in GEMINI_MODELS:
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        response_mime_type="application/json",
                        response_json_schema=schema,
                        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
                    ),
                )
                return response.text or None  # empty when blocked by safety filters
            except errors.ClientError as e:
                if e.code == 429:
                    raise LLMError(429, "Free-tier rate limit reached - try again in a minute.") from e
                raise LLMError(503, "AI explanations are not configured on this server.") from e
            except (errors.ServerError, httpx.TimeoutException):
                continue  # overloaded or timed out - try the next model
        raise LLMError(504, "The AI service is busy right now - please retry in a moment.")

    return generate


def generator_from_env() -> GenerateJson | None:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return claude_generator()
    if os.environ.get("GEMINI_API_KEY"):
        return gemini_generator()
    return None
