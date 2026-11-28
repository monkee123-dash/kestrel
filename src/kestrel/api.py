"""Local HTTP API and web interface. Binds to 127.0.0.1 only."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from kestrel import __version__
from kestrel.config import Settings, data_dir, get_secret
from kestrel.db import History
from kestrel.shield.engine import InvalidTarget, Shield
from kestrel.shield.onchain import Approval, revoke_link
from kestrel.shield.sources import CHAINS, SourceUnavailable, make_client

WEB_DIR = Path(__file__).parent / "web"


class CheckRequest(BaseModel):
    target: str = Field(min_length=1, max_length=200_000)
    chain_id: str = "1"


class ApprovalsResponse(BaseModel):
    owner: str
    chain_id: str
    revoke_url: str
    approvals: list[Approval]


def create_app(home: Path | None = None) -> FastAPI:
    base = home or data_dir()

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
        try:
            yield
        finally:
            await client.aclose()

    app = FastAPI(title="Kestrel", version=__version__, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
    # Blocks DNS-rebinding: a malicious web page can't talk to this local API by
    # pointing its own domain at 127.0.0.1.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.exception_handler(InvalidTarget)
    async def _invalid(_: Request, exc: InvalidTarget) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": str(exc)})

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "version": __version__,
            "keys": {"goplus": bool(get_secret("goplus")), "etherscan": bool(get_secret("etherscan"))},
            "chains": CHAINS,
            "default_chain": Settings.load().default_chain,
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

    if (WEB_DIR / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> FileResponse:
            candidate = (WEB_DIR / path).resolve()
            if path and candidate.is_file() and WEB_DIR.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(WEB_DIR / "index.html")

    return app
