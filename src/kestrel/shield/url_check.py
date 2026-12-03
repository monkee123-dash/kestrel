"""Checks on a link before the user opens it or connects a wallet.

Works offline for lookalike and bait-word checks; uses the ScamSniffer blacklist and
GoPlus phishing-site lookup when they are reachable.
"""

from __future__ import annotations

import ipaddress
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

from kestrel.shield.models import Finding, Severity

# Official domains for the brands that drainer sites copy most often. A host is
# trusted for a brand only if it is one of these or a subdomain of one.
OFFICIAL_DOMAINS: dict[str, tuple[str, ...]] = {
    "metamask": ("metamask.io",),
    "uniswap": ("uniswap.org", "app.uniswap.org"),
    "opensea": ("opensea.io",),
    "phantom": ("phantom.app", "phantom.com"),
    "coinbase": ("coinbase.com",),
    "binance": ("binance.com", "binance.us"),
    "ledger": ("ledger.com",),
    "trezor": ("trezor.io",),
    "layerzero": ("layerzero.network",),
    "arbitrum": ("arbitrum.io", "arbitrum.foundation"),
    "optimism": ("optimism.io",),
    "zksync": ("zksync.io",),
    "starknet": ("starknet.io",),
    "jupiter": ("jup.ag",),
    "etherscan": ("etherscan.io",),
    "revoke": ("revoke.cash",),
    "blur": ("blur.io",),
    "lido": ("lido.fi",),
    "aave": ("aave.com",),
    "pancakeswap": ("pancakeswap.finance",),
    "rabby": ("rabby.io",),
    "walletconnect": ("walletconnect.com", "walletconnect.network", "reown.com"),
    "eigenlayer": ("eigenlayer.xyz",),
    "hyperliquid": ("hyperliquid.xyz",),
    "coingecko": ("coingecko.com",),
    "superteam": ("superteam.fun",),
}

DISPLAY_NAMES = {
    "metamask": "MetaMask",
    "opensea": "OpenSea",
    "layerzero": "LayerZero",
    "zksync": "zkSync",
    "pancakeswap": "PancakeSwap",
    "walletconnect": "WalletConnect",
    "eigenlayer": "EigenLayer",
    "coingecko": "CoinGecko",
    "revoke": "Revoke.cash",
    "starknet": "Starknet",
}


def display_name(brand: str) -> str:
    return DISPLAY_NAMES.get(brand, brand.title())


# Words drainer sites put in their hostnames to rush people.
BAIT_WORDS = (
    "claim",
    "airdrop",
    "reward",
    "giveaway",
    "bonus",
    "eligib",
    "verify",
    "validate",
    "restore",
    "rectify",
    "migrate",
    "unlock",
)

# Brands that are also ordinary words. These only match as a whole token, so a
# site like "ledgerinsights.com" isn't flagged as imitating Ledger.
COMMON_WORD_BRANDS = {"ledger", "phantom", "optimism", "jupiter", "revoke", "blur", "lido"}

# Ordinary words that happen to be one or two letters from a brand name. A host made
# of these isn't a lookalike: "finance.yahoo.com" isn't imitating Binance.
NEAR_MISS_WORDS = {"finance", "tremor", "trevor", "rabbit", "rabbi", "tabby", "gabby", "starlet"}

SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy", "shorturl.at", "tiny.cc"}

LOW_REPUTATION_TLDS = {"top", "click", "icu", "cfd", "sbs", "buzz", "monster", "rest", "cyou", "lol", "quest"}

# Common two-part public suffixes, enough for a good registrable-domain guess
# without bundling the full Public Suffix List.
TWO_PART_SUFFIXES = {"co.uk", "com.au", "net.au", "org.au", "co.nz", "com.br", "co.jp", "com.cn", "co.in", "com.sg"}

# Characters that look alike once lowercased. Applied before comparing to brands.
HOMOGLYPHS = str.maketrans(
    {
        "0": "o",
        "1": "l",
        "3": "e",
        "5": "s",
        "@": "a",
        "$": "s",
        "|": "l",
        # Cyrillic and Greek letters that render like Latin ones.
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ԁ": "d",
        "ѕ": "s",
        "ո": "n",
        "ɡ": "g",
        "к": "k",
        "м": "m",
        "т": "t",
        "ο": "o",
        "α": "a",
        "ν": "v",
        "ι": "i",
        "κ": "k",
        "ρ": "p",
        "τ": "t",
        "ε": "e",
    }
)
MULTI_GLYPHS = (("rn", "m"), ("vv", "w"), ("cl", "d"))


@dataclass(frozen=True)
class ParsedUrl:
    raw: str
    scheme: str
    host: str  # unicode form, lowercased
    ascii_host: str  # punycode form
    registrable: str  # best guess at example.com


def parse(raw: str) -> ParsedUrl | None:
    text = raw.strip()
    if not text:
        return None
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        return None
    try:
        unicode_host = host.encode("ascii").decode("idna") if host.isascii() else host
        ascii_host = unicode_host.encode("idna").decode("ascii")
    except UnicodeError:
        unicode_host, ascii_host = host, host
    return ParsedUrl(
        raw=raw.strip(),
        scheme=parts.scheme.lower(),
        host=unicode_host,
        ascii_host=ascii_host,
        registrable=registrable_domain(unicode_host),
    )


def registrable_domain(host: str) -> str:
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in TWO_PART_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def is_official(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def official_brand(host: str) -> str | None:
    for brand, domains in OFFICIAL_DOMAINS.items():
        if is_official(host, domains):
            return brand
    return None


def skeleton(text: str) -> str:
    """Reduce a string to a comparable form: strip accents, map homoglyphs."""
    decomposed = unicodedata.normalize("NFKD", text)
    base = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    base = base.translate(HOMOGLYPHS)
    for many, one in MULTI_GLYPHS:
        base = base.replace(many, one)
    return base


def edit_distance(a: str, b: str) -> int:
    """Optimal string alignment distance (Levenshtein plus adjacent swaps)."""
    rows = [list(range(len(b) + 1))] + [[i] + [0] * len(b) for i in range(1, len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            rows[i][j] = min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                rows[i][j] = min(rows[i][j], rows[i - 2][j - 2] + 1)
    return rows[-1][-1]


def impersonated_brand(parsed: ParsedUrl) -> str | None:
    """Return the brand this host imitates, or None.

    A host imitates a brand when it is not on that brand's official domains and either
    contains the brand name or is within a small edit distance of it after homoglyph
    normalisation. Short brands need an exact skeleton match to avoid false alarms.
    """
    if official_brand(parsed.host):
        return None
    labels = [skeleton(x) for x in parsed.host.split(".")[:-1]]
    tokens = [t for label in labels for t in label.replace("_", "-").split("-") if t]
    # Hyphens and underscores dropped, so "meta-mask.io" and "uni_swap.org" still match.
    joined = "".join(tokens)
    for brand in OFFICIAL_DOMAINS:
        if len(brand) >= 5 and brand not in COMMON_WORD_BRANDS and brand in joined:
            return brand
        for token in tokens:
            if token == brand:
                return brand
            limit = 1 if len(brand) <= 6 else 2
            if token in NEAR_MISS_WORDS:
                continue
            if len(brand) >= 5 and abs(len(token) - len(brand)) <= limit and edit_distance(token, brand) <= limit:
                return brand
    return None


def offline_findings(parsed: ParsedUrl) -> list[Finding]:
    """Checks that need no network. Always run."""
    out: list[Finding] = []
    source = "Kestrel link rules"

    brand = impersonated_brand(parsed)
    if brand:
        official = ", ".join(OFFICIAL_DOMAINS[brand])
        out.append(
            Finding(
                code="url.lookalike",
                severity=Severity.DANGER,
                title=f"This site imitates {display_name(brand)}",
                detail=f"The address looks like {display_name(brand)} but isn't one of its official sites ({official}). Fake copies of popular apps are the most common way wallets get drained.",
                source=source,
            )
        )

    if parsed.host != parsed.ascii_host:
        out.append(
            Finding(
                code="url.punycode",
                severity=Severity.CAUTION,
                title="The address uses look-alike characters",
                detail=f"It contains non-English letters that display like normal ones. Its real address is {parsed.ascii_host}.",
                source=source,
            )
        )

    if not official_brand(parsed.host):
        hits = [w for w in BAIT_WORDS if w in parsed.host]
        if hits:
            out.append(
                Finding(
                    code="url.bait_words",
                    severity=Severity.CAUTION,
                    title="The address uses airdrop or claim bait words",
                    detail=f'Words like "{hits[0]}" in a domain name are a common drainer pattern. Real projects announce claims on their main site.',
                    source=source,
                )
            )

    try:
        ipaddress.ip_address(parsed.host.strip("[]"))
        out.append(
            Finding(
                code="url.ip_host",
                severity=Severity.CAUTION,
                title="The link points to a raw IP address",
                detail="Legitimate crypto apps use a domain name. A bare IP address hides who runs the site.",
                source=source,
            )
        )
    except ValueError:
        pass

    if parsed.registrable in SHORTENERS:
        out.append(
            Finding(
                code="url.shortener",
                severity=Severity.CAUTION,
                title="This is a shortened link",
                detail="A link shortener hides the real destination. Open it in a safe place first, then check the address it leads to.",
                source=source,
            )
        )

    if parsed.scheme == "http":
        out.append(
            Finding(
                code="url.no_https",
                severity=Severity.CAUTION,
                title="The connection isn't encrypted",
                detail="The link uses http, not https. Never connect a wallet over an unencrypted page.",
                source=source,
            )
        )

    tld = parsed.host.rsplit(".", 1)[-1]
    if tld in LOW_REPUTATION_TLDS and not official_brand(parsed.host):
        out.append(
            Finding(
                code="url.cheap_tld",
                severity=Severity.INFO,
                title=f"The .{tld} ending is popular with throwaway sites",
                detail="This alone proves nothing, but it's worth noting alongside other signs.",
                source=source,
            )
        )
    return out


def blacklist_finding(parsed: ParsedUrl, blacklist: set[str]) -> Finding | None:
    """Match the host or any parent domain against a known-scam domain list."""
    labels = parsed.host.split(".")
    candidates = {".".join(labels[i:]) for i in range(len(labels) - 1)} | {parsed.ascii_host}
    if candidates & blacklist:
        return Finding(
            code="url.blacklisted",
            severity=Severity.DANGER,
            title="This domain is on a known-scam list",
            detail="ScamSniffer's public phishing database lists this domain as a wallet drainer.",
            source="ScamSniffer blacklist",
        )
    return None
