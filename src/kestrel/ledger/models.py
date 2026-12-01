"""What one Ledger entry records. The fields follow what the ATO asks crypto holders to keep:
the date, the value in Australian dollars, what it was for, the wallet, and the transaction."""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


class Kind(StrEnum):
    INCOME = "income"  # paid in crypto for work, or staking rewards
    AIRDROP = "airdrop"
    BUY = "buy"
    SELL = "sell"
    SWAP = "swap"  # one crypto for another


KIND_LABELS: dict[str, str] = {
    "income": "Income received in crypto",
    "airdrop": "Airdrop received",
    "buy": "Bought with AUD",
    "sell": "Sold for AUD",
    "swap": "Swapped for another crypto",
}

INCOME_CATEGORIES: dict[str, str] = {
    "bounty": "Bounty",
    "freelance": "Freelance or contract work",
    "staking": "Staking reward",
    "other": "Other income",
}

ASSET_RE = re.compile(r"^[A-Z0-9.\-]{1,15}$")


class EntryIn(BaseModel):
    kind: Kind
    date: date
    asset: str = Field(min_length=1, max_length=15, description="Ticker of the crypto received, bought, sold or swapped away")
    amount: float = Field(gt=0)
    aud_value: float = Field(ge=0, description="Market value in AUD at the time. For a sale, what you received.")
    fee_aud: float = Field(default=0.0, ge=0)
    category: str = Field(default="", description="For income: bounty, freelance, staking or other")
    to_asset: str = Field(default="", max_length=15, description="For a swap: the crypto received")
    to_amount: float | None = Field(default=None, gt=0)
    for_services: bool = Field(default=False, description="For an airdrop: received in return for work or services")
    wallet: str = Field(default="", max_length=120, description="Public address or exchange account. Never a private key.")
    tx_hash: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=300, description="Why you received it, e.g. the bounty's name")
    counterparty: str = Field(default="", max_length=120)
    link: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=2000)

    @field_validator("asset", "to_asset")
    @classmethod
    def _ticker(cls, v: str) -> str:
        v = v.strip().upper()
        if v and not ASSET_RE.match(v):
            raise ValueError("Use the coin's ticker, like ETH or USDC.")
        return v

    @field_validator("wallet")
    @classmethod
    def _no_secrets(cls, v: str) -> str:
        v = v.strip()
        words = v.split()
        if len(words) >= 12 or re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", v):
            raise ValueError("That looks like a seed phrase or private key. Never enter those anywhere. Use a public address.")
        return v

    @model_validator(mode="after")
    def _kind_fields(self) -> EntryIn:
        if self.kind is Kind.INCOME and self.category not in INCOME_CATEGORIES:
            raise ValueError("Choose what the income was for: bounty, freelance, staking or other.")
        if self.kind is Kind.SWAP and (not self.to_asset or self.to_amount is None):
            raise ValueError("A swap needs the crypto you received and how much.")
        if self.kind is not Kind.INCOME:
            self.category = ""
        return self


class Entry(EntryIn):
    id: int
    created_at: str
