"""HTTP routes for the Paper Desk, the Ledger and Kestrel Pro."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from kestrel.config import Settings
from kestrel.ledger.models import INCOME_CATEGORIES, KIND_LABELS, EntryIn
from kestrel.ledger.store import Ledger, report_csv
from kestrel.ledger.tax import NOTES, YearSummary, compute
from kestrel.paper.backtest import run_backtest
from kestrel.paper.desk import BotSpec, PaperDesk, ProRequired, StartSpec
from kestrel.paper.disclosure import DISCLOSURE, DISCLOSURE_VERSION
from kestrel.paper.market import DEFAULT_SYMBOL, DEFAULT_VENUE, TIMEFRAMES, VENUES
from kestrel.paper.models import OrderRequest
from kestrel.paper.risk import RiskLimits
from kestrel.paper.strategies import STRATEGIES
from kestrel.pro import licence
from kestrel.shield.sources import SourceUnavailable


class BacktestRequest(BaseModel):
    strategy: str = "sma_cross"
    symbol: str = DEFAULT_SYMBOL
    venue: str = DEFAULT_VENUE
    timeframe: str = "1h"
    days: int = Field(default=90, ge=7, le=365)
    starting_cash: float = Field(default=10_000, ge=100, le=10_000_000)


class BotToggle(BaseModel):
    enabled: bool


class LicenceKey(BaseModel):
    key: str = Field(min_length=10, max_length=2000)


class LedgerSettings(BaseModel):
    business_trader: bool


def _bad(exc: Exception, status: int = 422) -> HTTPException:
    return HTTPException(status_code=status, detail=str(exc))


def build_router(base: Path) -> APIRouter:
    r = APIRouter(prefix="/api")

    def desk(request: Request) -> PaperDesk:
        d: PaperDesk = request.app.state.desk
        return d

    def ledger(request: Request) -> Ledger:
        led: Ledger = request.app.state.ledger
        return led

    def pro() -> bool:
        return licence.is_pro(base)

    def require_ack() -> None:
        if Settings.load(base).paper_disclosure_ack < DISCLOSURE_VERSION:
            raise HTTPException(status_code=428, detail="Read and accept the Paper Desk risk notice first.")

    # ----- Paper Desk ----------------------------------------------------------
    @r.get("/paper/disclosure")
    async def disclosure() -> dict[str, Any]:
        return {
            "version": DISCLOSURE_VERSION,
            "items": [{"title": t, "detail": d} for t, d in DISCLOSURE],
            "accepted": Settings.load(base).paper_disclosure_ack >= DISCLOSURE_VERSION,
        }

    @r.post("/paper/disclosure")
    async def accept_disclosure() -> dict[str, bool]:
        s = Settings.load(base)
        s.paper_disclosure_ack = DISCLOSURE_VERSION
        s.save(base)
        return {"ok": True}

    @r.get("/paper")
    async def paper_status(request: Request) -> dict[str, Any]:
        status = await desk(request).status()
        is_pro = pro()
        status["strategies"] = [
            {"id": s.id, "title": s.title, "summary": s.summary, "free": s.free, "available": s.free or is_pro}
            for s in STRATEGIES.values()
        ]
        status["timeframes"] = list(TIMEFRAMES)
        status["candle_venues"] = [k for k, (_, candles) in VENUES.items() if candles]
        status["accepted"] = Settings.load(base).paper_disclosure_ack >= DISCLOSURE_VERSION
        return status

    @r.post("/paper/start")
    async def paper_start(spec: StartSpec, request: Request) -> dict[str, bool]:
        require_ack()
        try:
            desk(request).start(spec)
        except ValueError as exc:
            raise _bad(exc) from exc
        return {"ok": True}

    @r.put("/paper/limits")
    async def paper_limits(limits: RiskLimits, request: Request) -> dict[str, bool]:
        try:
            desk(request).set_limits(limits)
        except ValueError as exc:
            raise _bad(exc) from exc
        return {"ok": True}

    @r.post("/paper/orders")
    async def paper_order(req: OrderRequest, request: Request) -> dict[str, Any]:
        require_ack()
        try:
            res = await desk(request).place(req)
        except SourceUnavailable as exc:
            raise _bad(exc, 503) from exc
        except ValueError as exc:
            raise _bad(exc) from exc
        return res.model_dump(mode="json")

    @r.get("/paper/quote")
    async def paper_quote(symbol: str, request: Request) -> dict[str, Any]:
        try:
            return await desk(request).quote(symbol)
        except SourceUnavailable as exc:
            raise _bad(exc, 503) from exc
        except ValueError as exc:
            raise _bad(exc) from exc

    @r.delete("/paper/orders/{order_id}")
    async def paper_cancel(order_id: int, request: Request) -> dict[str, bool]:
        return {"ok": desk(request).cancel(order_id)}

    @r.post("/paper/tick")
    async def paper_tick(request: Request) -> dict[str, list[str]]:
        return {"notes": await desk(request).tick()}

    @r.post("/paper/backtest")
    async def paper_backtest(req: BacktestRequest, request: Request) -> dict[str, Any]:
        strategy = STRATEGIES.get(req.strategy)
        if strategy is None:
            raise HTTPException(status_code=404, detail="Unknown strategy")
        if not strategy.free and not pro():
            raise HTTPException(status_code=402, detail=f"{strategy.title} is part of Kestrel Pro.")
        if req.timeframe not in TIMEFRAMES:
            raise HTTPException(status_code=422, detail="Unsupported timeframe")
        market = request.app.state.market_for(req.venue)
        try:
            rules = await market.rules(req.symbol)
            candles = await market.history(req.symbol, req.timeframe, req.days)
            result = run_backtest(candles, strategy, rules, timeframe=req.timeframe, starting_cash=req.starting_cash)
        except SourceUnavailable as exc:
            raise _bad(exc, 503) from exc
        except ValueError as exc:
            raise _bad(exc) from exc
        finally:
            await market.close()
        data = result.model_dump(mode="json")
        data["trades"] = data["trades"][-200:]
        data["venue"] = req.venue
        return data

    @r.post("/paper/bots")
    async def paper_add_bot(spec: BotSpec, request: Request) -> dict[str, int]:
        require_ack()
        try:
            return {"id": desk(request).add_bot(spec)}
        except ProRequired as exc:
            raise _bad(exc, 402) from exc
        except ValueError as exc:
            raise _bad(exc) from exc

    @r.patch("/paper/bots/{bot_id}")
    async def paper_toggle_bot(bot_id: int, body: BotToggle, request: Request) -> dict[str, bool]:
        return {"ok": desk(request).set_bot(bot_id, body.enabled)}

    @r.delete("/paper/bots/{bot_id}")
    async def paper_remove_bot(bot_id: int, request: Request) -> dict[str, bool]:
        return {"ok": desk(request).remove_bot(bot_id)}

    @r.get("/paper/events")
    async def paper_events(request: Request) -> list[dict[str, Any]]:
        return desk(request).events()

    # ----- Ledger --------------------------------------------------------------
    def years(request: Request) -> list[YearSummary]:
        return compute(ledger(request).all(), business=Settings.load(base).business_trader)

    @r.get("/ledger")
    async def ledger_list(request: Request) -> dict[str, Any]:
        entries = ledger(request).all()
        summaries = years(request)
        return {
            "entries": [e.model_dump(mode="json") for e in entries],
            "kinds": KIND_LABELS,
            "categories": INCOME_CATEGORIES,
            "years": [
                {
                    "fy": y.fy,
                    "label": y.label,
                    "income_total": y.income_total,
                    "disposals": len(y.disposals),
                    "warnings": y.warnings,
                }
                for y in reversed(summaries)
            ],
            "business_trader": Settings.load(base).business_trader,
            "pro": pro(),
            "notes": NOTES,
        }

    @r.post("/ledger")
    async def ledger_add(e: EntryIn, request: Request) -> dict[str, Any]:
        return ledger(request).add(e).model_dump(mode="json")

    @r.put("/ledger/{entry_id}")
    async def ledger_update(entry_id: int, e: EntryIn, request: Request) -> dict[str, bool]:
        if not ledger(request).update(entry_id, e):
            raise HTTPException(status_code=404, detail="Not found")
        return {"ok": True}

    @r.delete("/ledger/{entry_id}")
    async def ledger_delete(entry_id: int, request: Request) -> dict[str, bool]:
        return {"ok": ledger(request).delete(entry_id)}

    @r.put("/ledger-settings")
    async def ledger_settings(body: LedgerSettings) -> dict[str, bool]:
        s = Settings.load(base)
        s.business_trader = body.business_trader
        s.save(base)
        return {"ok": True}

    @r.get("/ledger-export.csv", response_class=PlainTextResponse)
    async def ledger_export(request: Request) -> PlainTextResponse:
        return PlainTextResponse(
            ledger(request).entries_csv(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="kestrel-ledger.csv"'},
        )

    def year_or_404(request: Request, fy: int) -> YearSummary:
        if not pro():
            raise HTTPException(status_code=402, detail="The tax summary is part of Kestrel Pro. The CSV export is free.")
        for y in years(request):
            if y.fy == fy:
                return y
        raise HTTPException(status_code=404, detail="No entries in that financial year")

    @r.get("/ledger/report/{fy}")
    async def ledger_report(fy: int, request: Request) -> dict[str, Any]:
        return {**year_or_404(request, fy).model_dump(mode="json"), "notes": NOTES}

    @r.get("/ledger-report/{fy}.csv", response_class=PlainTextResponse)
    async def ledger_report_csv(fy: int, request: Request) -> PlainTextResponse:
        y = year_or_404(request, fy)
        return PlainTextResponse(
            report_csv(y),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="kestrel-tax-summary-FY{y.fy}.csv"'},
        )

    @r.get("/ledger-price")
    async def ledger_price(asset: str, day: date) -> dict[str, Any]:
        from kestrel.ledger.prices import aud_price

        try:
            return await aud_price(asset, day)
        except SourceUnavailable as exc:
            raise _bad(exc, 503) from exc

    # ----- Pro -----------------------------------------------------------------
    @r.get("/pro")
    async def pro_status() -> dict[str, Any]:
        return licence.status(base)

    @r.post("/pro")
    async def pro_activate(body: LicenceKey) -> dict[str, Any]:
        try:
            licence.activate(base, body.key)
        except licence.LicenceError as exc:
            raise _bad(exc) from exc
        return licence.status(base)

    @r.delete("/pro")
    async def pro_deactivate() -> dict[str, Any]:
        licence.deactivate(base)
        return licence.status(base)

    return r
