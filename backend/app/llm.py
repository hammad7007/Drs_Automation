"""The one place that talks to the AI provider.

To change provider, replace `complete_json` and `generate_image`; callers only
depend on their signatures.
"""
import base64
import time
from typing import NamedTuple, TypeVar

from openai import OpenAI
from pydantic import BaseModel

from app.config import settings

T = TypeVar("T", bound=BaseModel)

_cached_key: str | None = None
_cached_client: OpenAI | None = None


class LLMUnavailable(Exception):
    """No provider key configured, or the provider returned nothing usable."""


class Usage(NamedTuple):
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    units: int = 0  # web searches or images, which are billed per call
    duration_ms: int = 0


def _client() -> OpenAI:
    global _cached_key, _cached_client
    if not settings.openai_api_key:
        raise LLMUnavailable("OPENAI_API_KEY is not configured")
    if _cached_client is None or _cached_key != settings.openai_api_key:
        _cached_client = OpenAI(api_key=settings.openai_api_key, timeout=300, max_retries=2)
        _cached_key = settings.openai_api_key
    return _cached_client


def complete_json(
    *,
    system: str,
    user: str,
    schema: type[T],
    web_domains: list[str] | None = None,
    model: str | None = None,
) -> tuple[T, Usage]:
    """One request, answer validated against `schema`.

    With `web_domains`, the model may search the web, restricted to those domains.
    Pass `model=settings.openai_fast_model` for routine tasks (translation, safety review,
    topic planning, lightweight revisions) to reduce token spend and latency.
    """
    chosen_model = model or settings.openai_model
    tools = [{"type": "web_search", "filters": {"allowed_domains": web_domains}}] if web_domains else []
    started = time.perf_counter()
    response = _client().responses.parse(
        model=chosen_model,
        input=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        text_format=schema,
        tools=tools,
    )
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if response.output_parsed is None:  # refusal or empty output
        raise LLMUnavailable("The model returned no structured output")
    usage = response.usage
    return response.output_parsed, Usage(
        "openai",
        response.model,
        usage.input_tokens if usage else 0,
        usage.output_tokens if usage else 0,
        sum(1 for item in response.output if item.type == "web_search_call"),
        elapsed_ms,
    )


def generate_image(prompt: str) -> tuple[bytes, Usage]:
    """A square PNG illustration."""
    started = time.perf_counter()
    result = _client().images.generate(
        model=settings.openai_image_model,
        prompt=prompt,
        size="1024x1024",
        quality=settings.openai_image_quality,
    )
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if not result.data or not result.data[0].b64_json:
        raise LLMUnavailable("The image model returned no image")
    usage = result.usage
    return base64.b64decode(result.data[0].b64_json), Usage(
        "openai",
        settings.openai_image_model,
        usage.input_tokens if usage else 0,
        usage.output_tokens if usage else 0,
        1,
        elapsed_ms,
    )
