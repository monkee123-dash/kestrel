"""Thin clients for the public data Shield uses.

Every client returns parsed data or raises ``SourceUnavailable``. Callers turn that
into a ``CheckStatus(ran=False)`` so the user can see which checks didn't run, rather
than mistaking a silent failure for a clean result.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

from kestrel import __version__

USER_AGENT = f"kestrel/{__version__}"
TIMEOUT = httpx.Timeout(12.0, connect=6.0)

GOPLUS_BASE = "https://api.gopluslabs.io/api"
SCAMSNIFFER_DOMAINS = "https://raw.githubusercontent.com/scamsniffer/scam-database/main/blacklist/domains.json"
ETHERSCAN_V2 = "https://api.etherscan.io/v2/api"

CHAINS: dict[str, str] = {
    "1": "Ethereum",
    "56": "BNB Chain",
    "137": "Polygon",
    "42161": "Arbitrum One",
    "10": "Optimism",
    "8453": "Base",
    "324": "zkSync Era",
    "59144": "Linea",
    "534352": "Scroll",
    "43114": "Avalanche C-Chain",
}


class SourceUnavailable(Exception):
    """The source could not be reached or returned an unusable answer."""


class _TTLCache:
    def __init__(self, ttl_seconds: float) -> None:
        self.ttl = ttl_seconds
        self._data: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        hit = self._data.get(key)
        if hit and time.monotonic() - hit[0] < self.ttl:
            return hit[1]
        return None

    def put(self, key: str, value: Any) -> None:
        self._data[key] = (time.monotonic(), value)


class GoPlus:
    """GoPlus Security API. Works without a key on the free tier; a key raises limits."""

    def __init__(self, client: httpx.AsyncClient, access_token: str | None = None) -> None:
        self.client = client
        self.token = access_token
        self.cache = _TTLCache(ttl_seconds=300)

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        key = path + json.dumps(params or {}, sort_keys=True)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        headers = {"Authorization": self.token} if self.token else {}
        try:
            resp = await self.client.get(f"{GOPLUS_BASE}{path}", params=params, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"GoPlus unreachable: {exc.__class__.__name__}") from exc
        if body.get("code") != 1:
            raise SourceUnavailable(f"GoPlus answered code {body.get('code')}: {body.get('message', '')}".strip())
        result = body.get("result")
        self.cache.put(key, result)
        return result

    async def token_security(self, chain_id: str, address: str) -> dict[str, Any] | None:
        result = await self._get(f"/v1/token_security/{chain_id}", {"contract_addresses": address})
        if not isinstance(result, dict):
            return None
        return result.get(address.lower()) or None

    async def address_security(self, chain_id: str, address: str) -> dict[str, Any]:
        result = await self._get(f"/v1/address_security/{address}", {"chain_id": chain_id})
        return result if isinstance(result, dict) else {}

    async def phishing_site(self, url: str) -> dict[str, Any]:
        result = await self._get("/v1/phishing_site", {"url": url})
        return result if isinstance(result, dict) else {}

    async def token_approvals(self, chain_id: str, owner: str) -> list[dict[str, Any]]:
        result = await self._get(f"/v2/token_approval_security/{chain_id}", {"addresses": owner})
        return result if isinstance(result, list) else []


class ScamSniffer:
    """ScamSniffer's open phishing-domain list, cached on disk for a day.

    The list is downloaded at runtime from ScamSniffer's public repository and is never
    bundled with Kestrel.
    """

    MAX_AGE = 24 * 3600

    def __init__(self, client: httpx.AsyncClient, cache_dir: Path) -> None:
        self.client = client
        self.path = cache_dir / "scamsniffer-domains.json"
        self._domains: set[str] | None = None

    async def domains(self) -> set[str]:
        if self._domains is not None:
            return self._domains
        fresh = self.path.exists() and time.time() - self.path.stat().st_mtime < self.MAX_AGE
        if not fresh:
            try:
                resp = await self.client.get(SCAMSNIFFER_DOMAINS)
                resp.raise_for_status()
                data = resp.json()
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(data))
            except (httpx.HTTPError, ValueError, OSError):
                if not self.path.exists():
                    raise SourceUnavailable("ScamSniffer list unreachable and no cached copy") from None
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError) as exc:
            raise SourceUnavailable("ScamSniffer cache unreadable") from exc
        self._domains = {str(d).strip().lower() for d in data if isinstance(d, str)}
        return self._domains


class Etherscan:
    """Verified contract source via Etherscan's multichain V2 API (user's own key)."""

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self.client = client
        self.key = api_key

    async def source_code(self, chain_id: str, address: str) -> str | None:
        params = {"chainid": chain_id, "module": "contract", "action": "getsourcecode", "address": address, "apikey": self.key}
        try:
            resp = await self.client.get(ETHERSCAN_V2, params=params)
            resp.raise_for_status()
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"Etherscan unreachable: {exc.__class__.__name__}") from exc
        if body.get("status") != "1":
            raise SourceUnavailable(f"Etherscan: {body.get('result') or body.get('message')}")
        entries = body.get("result") or []
        source = entries[0].get("SourceCode", "") if entries else ""
        return source or None


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
