"""Ledger tax figures and Pro licence keys."""

from __future__ import annotations

import base64
from datetime import date
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from kestrel.ledger.models import Entry, EntryIn, Kind
from kestrel.ledger.store import Ledger, report_csv
from kestrel.ledger.tax import compute, fy_end_year, fy_label, held_over_12_months
from kestrel.pro import licence as lic

_n = 0


def entry(kind: str, day: str, asset: str, amount: float, aud: float, **kw: object) -> Entry:
    global _n
    _n += 1
    if kind == "income":
        kw.setdefault("category", "bounty")
    return Entry(
        id=_n, created_at="", kind=Kind(kind), date=date.fromisoformat(day), asset=asset, amount=amount, aud_value=aud, **kw
    )  # type: ignore[arg-type]


# ----- tax rules ---------------------------------------------------------------


def test_financial_year_boundaries() -> None:
    assert fy_end_year(date(2026, 6, 30)) == 2026
    assert fy_end_year(date(2026, 7, 1)) == 2027
    assert fy_label(2026) == "2025–26"


def test_twelve_months_excludes_both_days() -> None:
    assert not held_over_12_months(date(2025, 1, 1), date(2026, 1, 1))
    assert held_over_12_months(date(2025, 1, 1), date(2026, 1, 2))
    assert not held_over_12_months(date(2024, 2, 29), date(2025, 3, 1))
    assert held_over_12_months(date(2024, 2, 29), date(2025, 3, 2))


def test_bounty_income_then_fifo_sale() -> None:
    years = compute(
        [
            entry("income", "2025-08-01", "ETH", 0.5, 2000, reason="Superteam bounty"),
            entry("buy", "2025-09-01", "ETH", 1.0, 4000, fee_aud=20),
            entry("sell", "2026-03-01", "ETH", 1.0, 5000, fee_aud=10),
        ]
    )
    (y,) = years
    assert y.label == "2025–26"
    assert y.income_total == 2000 and y.income_by_category == {"bounty": 2000}
    (d,) = y.disposals
    assert d.cost_base == pytest.approx(2000 + 2010)  # half from the bounty, half from the purchase incl. half its fee
    assert d.proceeds == 4990
    assert d.gain == pytest.approx(980)
    assert y.net_capital_gain == pytest.approx(980)  # nothing held over 12 months


def test_discount_after_twelve_months() -> None:
    (y,) = [
        s
        for s in compute([entry("buy", "2024-07-10", "BTC", 1, 50_000), entry("sell", "2025-08-01", "BTC", 1, 80_000)])
        if s.disposals
    ]
    assert y.fy == 2026
    assert y.gains_discountable == pytest.approx(30_000)
    assert y.net_capital_gain == pytest.approx(15_000)


def test_losses_reduce_non_discount_gains_first() -> None:
    years = compute(
        [
            entry("buy", "2024-07-01", "BTC", 1, 10_000),
            entry("buy", "2025-07-05", "SOL", 10, 2_000),
            entry("buy", "2025-07-05", "ETH", 1, 6_000),
            entry("sell", "2025-08-01", "BTC", 1, 20_000),  # +10,000, discountable
            entry("sell", "2025-09-01", "SOL", 10, 4_000),  # +2,000, not
            entry("sell", "2025-10-01", "ETH", 1, 3_000),  # -3,000
        ]
    )
    y = years[-1]
    assert y.losses == pytest.approx(3000)
    # 3,000 loss wipes the 2,000 short-term gain, then 1,000 of the long-term gain; half of 9,000 remains.
    assert y.net_capital_gain == pytest.approx(4500)
    assert y.losses_carried_forward == 0


def test_losses_carry_forward_to_next_year() -> None:
    years = compute(
        [
            entry("buy", "2024-08-01", "ETH", 1, 5000),
            entry("sell", "2025-01-01", "ETH", 1, 4000),  # FY2025 loss 1,000
            entry("buy", "2025-08-01", "SOL", 1, 100),
            entry("sell", "2025-09-01", "SOL", 1, 600),  # FY2026 gain 500
        ]
    )
    fy25, fy26 = years
    assert fy25.losses_carried_forward == pytest.approx(1000)
    assert fy26.losses_brought_forward == pytest.approx(1000)
    assert fy26.net_capital_gain == 0 and fy26.losses_carried_forward == pytest.approx(500)


def test_airdrop_is_not_income_unless_for_services() -> None:
    (y,) = compute([entry("airdrop", "2025-09-01", "ARB", 100, 150), entry("sell", "2025-10-01", "ARB", 100, 200)])
    assert y.income_total == 0
    assert y.disposals[0].cost_base == pytest.approx(150)
    (y2,) = compute([entry("airdrop", "2025-09-01", "XYZ", 10, 90, for_services=True)])
    assert y2.income_total == 90


def test_swap_disposes_and_acquires() -> None:
    (y,) = compute(
        [
            entry("buy", "2025-08-01", "ETH", 1, 4000),
            entry("swap", "2025-09-01", "ETH", 1, 4500, to_asset="WETH", to_amount=1),
            entry("sell", "2025-10-01", "WETH", 1, 4600),
        ]
    )
    assert [d.asset for d in y.disposals] == ["ETH", "WETH"]
    assert y.disposals[0].gain == pytest.approx(500)
    assert y.disposals[1].cost_base == pytest.approx(4500)


def test_selling_more_than_recorded_warns() -> None:
    (y,) = compute([entry("sell", "2025-08-01", "DOGE", 100, 50)])
    assert y.disposals[0].unmatched_amount == 100
    assert y.warnings and "more than the ledger shows" in y.warnings[0]


def test_business_traders_get_no_discount() -> None:
    entries = [entry("buy", "2024-07-10", "BTC", 1, 50_000), entry("sell", "2025-08-01", "BTC", 1, 80_000)]
    assert compute(entries, business=True)[-1].net_capital_gain == pytest.approx(30_000)


def test_entry_validation() -> None:
    with pytest.raises(ValueError, match="what the income was for"):
        EntryIn(kind=Kind.INCOME, date=date(2025, 8, 1), asset="eth", amount=1, aud_value=1)
    with pytest.raises(ValueError, match="seed phrase"):
        EntryIn(kind=Kind.BUY, date=date(2025, 8, 1), asset="ETH", amount=1, aud_value=1, wallet=" ".join(["word"] * 12))
    e = EntryIn(kind=Kind.BUY, date=date(2025, 8, 1), asset="eth", amount=1, aud_value=1, category="bounty")
    assert e.asset == "ETH" and e.category == ""


def test_store_round_trip_and_csv(tmp_path: Path) -> None:
    led = Ledger(tmp_path / "k.db")
    a = led.add(
        EntryIn(
            kind=Kind.INCOME,
            date=date(2025, 8, 1),
            asset="USDC",
            amount=500,
            aud_value=760,
            category="bounty",
            reason="Docs bounty",
        )
    )
    led.add(EntryIn(kind=Kind.BUY, date=date(2025, 9, 1), asset="ETH", amount=0.1, aud_value=500, fee_aud=2))
    assert [e.asset for e in led.all()] == ["ETH", "USDC"]
    assert led.update(a.id, EntryIn(**{**a.model_dump(exclude={"id", "created_at"}), "aud_value": 770}))
    csv_text = led.entries_csv()
    assert csv_text.splitlines()[0].startswith("Date,Type,Category")
    assert "Docs bounty" in csv_text and "770.00" in csv_text
    assert led.delete(a.id) and len(led.all()) == 1


def test_report_csv_has_the_summary() -> None:
    (y,) = compute([entry("income", "2025-08-01", "USDC", 500, 760), entry("sell", "2025-09-01", "USDC", 500, 765)])
    text = report_csv(y)
    assert "financial year 2025–26" in text
    assert "Total crypto income,760.00" in text
    assert "Net capital gain,5.00" in text


# ----- licences ----------------------------------------------------------------


@pytest.fixture()
def keys() -> tuple[Ed25519PrivateKey, tuple[str, ...]]:
    k = Ed25519PrivateKey.generate()
    pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return k, (base64.b64encode(pub).decode(),)


def make(k: Ed25519PrivateKey, plan: str = "founding", expires: date | None = None) -> str:
    return lic.sign(lic.Licence(id="abc123", plan=plan, name="Test", issued=date(2026, 1, 1), expires=expires), k)  # type: ignore[arg-type]


def test_licence_signature_round_trip(keys: tuple[Ed25519PrivateKey, tuple[str, ...]]) -> None:
    k, pubs = keys
    text = make(k)
    assert text.startswith("KESTREL-PRO-")
    assert lic.verify(text, pubs).plan == "founding"
    assert lic.verify("\n" + text[:20] + " " + text[20:] + "\n", pubs).id == "abc123"  # pasted with line breaks


def test_forged_or_tampered_keys_fail(keys: tuple[Ed25519PrivateKey, tuple[str, ...]]) -> None:
    k, pubs = keys
    text = make(k)
    body, sig = text[len(lic.PREFIX) :].split(".")
    forged = (
        lic.PREFIX
        + base64.urlsafe_b64encode(b'{"id":"x","plan":"founding","issued":"2026-01-01"}').decode().rstrip("=")
        + "."
        + sig
    )
    with pytest.raises(lic.LicenceError, match="signature"):
        lic.verify(forged, pubs)
    other = Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    with pytest.raises(lic.LicenceError, match="signature"):
        lic.verify(text, (base64.b64encode(other).decode(),))  # signed by a key this build doesn't trust
    with pytest.raises(lic.LicenceError, match="doesn't look like"):
        lic.verify("ABCD-1234", pubs)


def test_build_without_a_public_key_refuses_every_key(keys: tuple[Ed25519PrivateKey, tuple[str, ...]]) -> None:
    with pytest.raises(lic.LicenceError, match="can't check Pro keys"):
        lic.verify(make(keys[0]), ())


def test_activation_expiry_and_grace(tmp_path: Path, keys: tuple[Ed25519PrivateKey, tuple[str, ...]]) -> None:
    k, pubs = keys
    yearly = make(k, "yearly", expires=date(2027, 1, 1))
    assert lic.status(tmp_path, public_keys=pubs)["pro"] is False
    lic.activate(tmp_path, yearly, today=date(2026, 6, 1), public_keys=pubs)
    assert (tmp_path / lic.LICENCE_FILE).stat().st_mode & 0o077 == 0
    assert lic.status(tmp_path, today=date(2026, 6, 1), public_keys=pubs)["pro"] is True
    grace = lic.status(tmp_path, today=date(2027, 1, 5), public_keys=pubs)
    assert grace["pro"] is True and "renew" in grace["message"]
    assert lic.status(tmp_path, today=date(2027, 1, 9), public_keys=pubs)["pro"] is False
    with pytest.raises(lic.LicenceError, match="expired"):
        lic.activate(tmp_path, yearly, today=date(2027, 2, 1), public_keys=pubs)
    lic.deactivate(tmp_path)
    assert lic.status(tmp_path, public_keys=pubs)["pro"] is False


def test_status_lists_what_pro_includes(tmp_path: Path) -> None:
    s = lic.status(tmp_path)
    assert s["pro"] is False
    assert any(f["title"] == "ATO-ready tax summary" for f in s["features"])
    assert any(not f["available"] for f in s["features"])  # planned items are labelled as planned
