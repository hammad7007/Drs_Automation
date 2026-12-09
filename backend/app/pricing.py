"""Central AI cost estimation from actual provider token & unit counts.

Never estimates tokens from text length; always uses the provider's reported
input_tokens, output_tokens, and billed units (web searches or images) combined
with the configured AI_PRICES price table.
"""
import json
from decimal import Decimal

from app.config import settings


def load_prices() -> dict:
    try:
        return json.loads(settings.ai_prices)
    except Exception:
        return {}


def estimate_cost_usd(
    kind: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    units: int = 0,
    prices: dict | None = None,
) -> float | None:
    """Return estimated USD cost for a single call or aggregate, or None if model is unpriced."""
    table = prices if prices is not None else load_prices()
    price = table.get(model)
    if isinstance(price, (list, tuple)) and len(price) >= 2:
        cost = (input_tokens * float(price[0]) + output_tokens * float(price[1])) / 1_000_000.0
        if kind == "research" and units:
            cost += units * float(table.get("web_search", 0))
        elif kind == "image" and units and input_tokens == 0 and output_tokens == 0:
            quality_key = f"image_{settings.openai_image_quality}"
            if quality_key in table:
                cost += units * float(table[quality_key])
        return cost
    if kind == "image" and units and model.startswith("gpt-image"):
        quality_key = f"image_{settings.openai_image_quality}"
        if quality_key in table:
            return units * float(table[quality_key])
    return None


def estimate_cost_decimal(
    kind: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    units: int = 0,
    prices: dict | None = None,
) -> Decimal | None:
    cost = estimate_cost_usd(kind, model, input_tokens, output_tokens, units, prices=prices)
    if cost is None:
        return None
    return Decimal(f"{cost:.6f}")
