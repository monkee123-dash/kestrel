"""Local HTTP API and web interface. Binds to 127.0.0.1 only."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from kestrel import __version__
from kestrel.airdrops.scout import ELIGIBILITY_LESSONS, AirdropScout
from kestrel.bounties.models import SKILLS
from kestrel.bounties.rank import checklist
from kestrel.bounties.service import BountyRadar, RadarResult
from kestrel.config import SECRET_NAMES, Settings, data_dir, delete_secret, get_secret, set_secret
from kestrel.db import History, Watchlist
from kestrel.ledger.store import Ledger
from kestrel.paper.desk import PaperDesk, PaperStore
from kestrel.paper.market import CcxtMarket, MarketData
from kestrel.pro.licence import is_pro
from kestrel.routes import build_router
from kestrel.shield.engine import ADDRESS_RE, InvalidTarget, Shield
from kestrel.shield.onchain import Approval, revoke_link
from kestrel.shield.sources import CHAINS, SourceUnavailable, make_client

WEB_DIR = Path(__file__).parent / "web"
TICK_SECONDS = 60


class CheckRequest(BaseModel):
    target: str = Field(min_length=1, max_length=200_000)
    chain_id: str = "1"


class Profile(BaseModel):
    wallet: str = ""
    skills: list[str] = Field(default_factory=list)
    default_chain: str = "1"


class KeyValue(BaseModel):
    value: str = Field(min_length=8, max_length=400)


class WatchItem(BaseModel):
    slug: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(default="", max_length=500)


class WatchUpdate(BaseModel):
    notes: str | None = Field(default=None, max_length=5000)
    last_used: str | None = Field(default=None, max_length=10)


class ApprovalsResponse(BaseModel):
    owner: str
    chain_id: str
    revoke_url: str
    approvals: list[Approval]


async def _ticker(desk: PaperDesk) -> None:
    """Check paper stops, resting orders and bots once a minute while the app is open."""
    while True:
        await asyncio.sleep(TICK_SECONDS)
        with contextlib.suppress(Exception):  # a data outage must never stop the loop
            await desk.tick()


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def create_app(
    home: Path | None = None, market_for: Callable[[str], MarketData] | None = None, run_ticker: bool = True
) -> FastAPI:
    base = home or data_dir()
    markets: Callable[[str], MarketData] = market_for or CcxtMarket

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = make_client()
        app.state.shield = Shield(
            client=client,
            cache_dir=base / "cache",
            goplus_token=get_secret("goplus"),
            etherscan_key=get_secret("etherscan"),
        )
        app.state.history = History(base / "kestrel.db")
        app.state.watchlist = Watchlist(base / "kestrel.db")
        app.state.radar = BountyRadar(client, superteam_key=get_secret("superteam"), github_token=get_secret("github"))
        app.state.scout = AirdropScout(client)
        app.state.market_for = markets
        app.state.desk = PaperDesk(PaperStore(base / "kestrel.db"), markets, is_pro=lambda: is_pro(base))
        app.state.ledger = Ledger(base / "kestrel.db")
        ticker = asyncio.create_task(_ticker(app.state.desk)) if run_ticker else None
        try:
            yield
        finally:
            if ticker:
                ticker.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await ticker
            await app.state.desk.close()
            await client.aclose()

    app = FastAPI(title="Kestrel", version=__version__, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
    # Blocks DNS-rebinding: a malicious web page can't talk to this local API by
    # pointing its own domain at 127.0.0.1.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next: Callable[[Request], Any]) -> Any:
        """Blocks cross-site request forgery: a web page open in the same browser can't add
        ledger entries, place paper orders or change settings by posting to this API."""
        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            own = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin != own):
                return JSONResponse(status_code=403, content={"error": "Requests from other websites aren't allowed."})
        return await call_next(request)

    @app.exception_handler(InvalidTarget)
    async def _invalid(_: Request, exc: InvalidTarget) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": str(exc)})

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "version": __version__,
            "keys": {name: bool(get_secret(name)) for name in ("goplus", "etherscan", "github", "superteam")},
            "chains": CHAINS,
            "default_chain": Settings.load(base).default_chain,
            "pro": is_pro(base),
        }

    @app.post("/api/check")
    async def check(req: CheckRequest, request: Request) -> dict[str, Any]:
        report = await request.app.state.shield.check(req.target, req.chain_id)
        check_id = request.app.state.history.add(report)
        return {"id": check_id, **report.model_dump(mode="json")}

    @app.get("/api/approvals/{chain_id}/{owner}", response_model=ApprovalsResponse)
    async def approvals(chain_id: str, owner: str, request: Request) -> ApprovalsResponse:
        try:
            items = await request.app.state.shield.approvals(owner, chain_id)
        except SourceUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return ApprovalsResponse(owner=owner, chain_id=chain_id, revoke_url=revoke_link(owner, chain_id), approvals=items)

    @app.get("/api/history")
    async def history(request: Request, limit: int = 25) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = request.app.state.history.recent(min(max(limit, 1), 200))
        return rows

    @app.get("/api/history/{check_id}")
    async def history_item(check_id: int, request: Request) -> dict[str, Any]:
        raw = request.app.state.history.get(check_id)
        if raw is None:
            raise HTTPException(status_code=404, detail="Not found")
        return {"id": check_id, **json.loads(raw)}

    @app.delete("/api/history")
    async def clear_history(request: Request) -> dict[str, bool]:
        request.app.state.history.clear()
        return {"ok": True}

    @app.get("/api/profile", response_model=Profile)
    async def get_profile() -> Profile:
        s = Settings.load(base)
        return Profile(wallet=s.wallet, skills=s.skills, default_chain=s.default_chain)

    @app.put("/api/profile", response_model=Profile)
    async def put_profile(p: Profile) -> Profile:
        wallet = p.wallet.strip()
        if wallet and not ADDRESS_RE.match(wallet):
            raise InvalidTarget("That isn't a public 0x wallet address. Kestrel never needs a private key or seed phrase.")
        if p.default_chain not in CHAINS:
            raise InvalidTarget("Unsupported chain.")
        skills = [k for k in p.skills if k in SKILLS]
        current = Settings.load(base)
        current.default_chain, current.wallet, current.skills = p.default_chain, wallet, skills
        current.save(base)
        return Profile(wallet=wallet, skills=skills, default_chain=p.default_chain)

    def use_keys() -> dict[str, bool]:
        """Hand the current keys to the running clients, so a new one works straight away."""
        found = {name: get_secret(name) for name in SECRET_NAMES}
        app.state.shield.use_keys(goplus=found["goplus"], etherscan=found["etherscan"])
        app.state.radar.use_keys(superteam=found["superteam"], github=found["github"])
        return {name: bool(v) for name, v in found.items()}

    @app.put("/api/keys/{name}")
    def put_key(name: str, body: KeyValue) -> dict[str, bool]:
        """Save an API key in the system keychain. Keys can be written here but never read back."""
        value = body.value.strip()
        if name not in SECRET_NAMES:
            raise HTTPException(status_code=404, detail="Unknown key")
        words = value.split()
        if len(words) > 1:
            raise InvalidTarget("An API key has no spaces. Never paste a recovery phrase anywhere.")
        try:
            set_secret(name, value)
        except Exception as exc:  # noqa: BLE001 - every keychain backend raises its own errors
            raise HTTPException(
                status_code=503,
                detail=f"This computer's keychain isn't available. Set KESTREL_{name.upper()}_KEY as an environment variable instead.",
            ) from exc
        return use_keys()

    @app.delete("/api/keys/{name}")
    def remove_key(name: str) -> dict[str, bool]:
        if name not in SECRET_NAMES:
            raise HTTPException(status_code=404, detail="Unknown key")
        delete_secret(name)
        return use_keys()

    @app.get("/api/skills")
    async def skills() -> dict[str, str]:
        return SKILLS

    @app.get("/api/bounties")
    async def bounties(request: Request, refresh: bool = False) -> dict[str, Any]:
        result: RadarResult = await request.app.state.radar.run(Settings.load(base).skills, refresh=refresh)
        return result.model_dump(mode="json")

    @app.get("/api/bounties/checklist/{kind}")
    async def bounty_checklist(kind: str) -> list[str]:
        return checklist(kind)

    @app.get("/api/airdrops")
    async def airdrops(request: Request, refresh: bool = False, limit: int = 60) -> dict[str, Any]:
        watched = {w["slug"] for w in request.app.state.watchlist.all()}
        try:
            protocols = await request.app.state.scout.protocols(refresh=refresh)
            source = {"name": "DefiLlama protocols", "ran": True, "note": f"{len(protocols)} tokenless protocols over $1M TVL"}
        except SourceUnavailable as exc:
            protocols = []
            source = {"name": "DefiLlama protocols", "ran": False, "note": str(exc)}
        top = [{**p.model_dump(mode="json"), "watched": p.slug in watched} for p in protocols[: max(1, min(limit, 300))]]
        return {"protocols": top, "source": source, "lessons": ELIGIBILITY_LESSONS}

    @app.get("/api/watchlist")
    async def watchlist(request: Request) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = request.app.state.watchlist.all()
        return rows

    @app.post("/api/watchlist")
    async def watch(item: WatchItem, request: Request) -> dict[str, bool]:
        request.app.state.watchlist.add(item.slug, item.name, item.url)
        return {"ok": True}

    @app.patch("/api/watchlist/{slug}")
    async def update_watch(slug: str, upd: WatchUpdate, request: Request) -> dict[str, bool]:
        if not request.app.state.watchlist.update(slug, notes=upd.notes, last_used=upd.last_used):
            raise HTTPException(status_code=404, detail="Not on your watchlist")
        return {"ok": True}

    @app.delete("/api/watchlist/{slug}")
    async def unwatch(slug: str, request: Request) -> dict[str, bool]:
        request.app.state.watchlist.remove(slug)
        return {"ok": True}

    @app.get("/api/today")
    async def today(request: Request) -> dict[str, Any]:
        """A short list of things worth the user's time this week. Each part fails on its own."""
        prof = Settings.load(base)
        out: dict[str, Any] = {"profile_complete": bool(prof.skills), "wallet": prof.wallet}
        radar = await request.app.state.radar.run(prof.skills)
        out["bounties"] = [
            b.model_dump(mode="json")
            for b in radar.listings
            if (not prof.skills or b.matched_skills)
            and not b.trust_warning
            and (b.reward_usd is not None or b.source != "GitHub bounty")
        ][:3]
        out["bounty_sources"] = [s.model_dump() for s in radar.sources]
        watched = {w["slug"] for w in request.app.state.watchlist.all()}
        try:
            protocols = await request.app.state.scout.protocols()
            out["protocols"] = [p.model_dump(mode="json") for p in protocols if p.slug not in watched][:3]
        except SourceUnavailable as exc:
            out["protocols"] = []
            out["protocols_error"] = str(exc)
        out["watchlist"] = request.app.state.watchlist.all()[:5]
        out["approvals"] = None
        if prof.wallet:
            try:
                items = await request.app.state.shield.approvals(prof.wallet, prof.default_chain)
                out["approvals"] = {
                    "total": len(items),
                    "risky": sum(1 for a in items if a.risk.value != "info"),
                    "danger": sum(1 for a in items if a.risk.value == "danger"),
                    "chain_id": prof.default_chain,
                }
            except (SourceUnavailable, InvalidTarget) as exc:
                out["approvals_error"] = str(exc)
        return out

    app.include_router(build_router(base))

    if (WEB_DIR / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> FileResponse:
            candidate = (WEB_DIR / path).resolve()
            if path and candidate.is_file() and WEB_DIR.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(WEB_DIR / "index.html")

    return app
