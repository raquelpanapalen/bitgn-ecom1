"""OpenAI list prices, USD per 1M tokens (standard tier, short context).

Source: https://developers.openai.com/api/docs/pricing (read 2026-11-25).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input: float
    cached_input: float
    output: float


PRICES: dict[str, Price] = {
    "gpt-6-luna": Price(0.10, 0.01, 0.50),
    "gpt-6.1-terra": Price(1.00, 0.05, 5.00),
    "gpt-4.1": Price(2.00, 0.50, 8.00),
    "gpt-4.1-2025-04-14": Price(2.00, 0.50, 8.00),
}


def cost_usd(model: str, prompt_tokens: int, cached_tokens: int, completion_tokens: int) -> float | None:
    """Cost of one call; None when the model has no known price."""
    price = PRICES.get(model)
    if price is None:
        return None
    uncached = prompt_tokens - cached_tokens
    return (
        uncached * price.input
        + cached_tokens * price.cached_input
        + completion_tokens * price.output
    ) / 1_000_000
