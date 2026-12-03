"""What every user reads, and agrees to, before the Paper Desk opens."""

from __future__ import annotations

DISCLOSURE_VERSION = 1

DISCLOSURE: list[tuple[str, str]] = [
    (
        "This is simulated trading",
        "Paper Desk uses live public prices but no real money. No order ever reaches an exchange, and Kestrel never asks "
        "for exchange API keys, so it can't trade, move or withdraw anything.",
    ),
    (
        "Simulated results are not real results",
        "Fills are estimated from the visible order book or from candles, with fees and slippage. Real fills can be worse, "
        "especially in fast markets or thin pairs. Past or simulated results don't predict future ones.",
    ),
    (
        "Most people who trade actively lose money",
        "Crypto prices can fall a long way, quickly. The built-in strategies are textbook examples to learn from, not "
        "recommendations, and none of them is expected to make money.",
    ),
    (
        "Fixed rules decide, not an AI",
        "Every paper order goes through a risk engine with fixed limits: how much one trade may lose, how much can sit in "
        "one coin, and a daily loss stop. An assistant can suggest a trade; the rules decide.",
    ),
    (
        "This isn't financial advice",
        "Kestrel gives general information only. It doesn't know your circumstances. Speak to a licensed adviser before "
        "making investment decisions.",
    ),
    (
        "Live trading isn't available",
        "Software that places real trades can need an Australian financial services licence. Kestrel keeps live mode "
        "locked until that has had a lawyer's review.",
    ),
]
