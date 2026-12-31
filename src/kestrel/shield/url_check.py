"""Checks on a link before the user opens it or connects a wallet.

Works offline for lookalike and bait-word checks; uses the ScamSniffer blacklist and
GoPlus phishing-site lookup when they are reachable.
"""

from __future__ import annotations

import ipaddress
import unicodedata
from dataclasses import dataclass
from datetime import datetime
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
    "ledger": ("ledger.com", "ledger.fr", "ledgerwallet.com"),
    "trezor": ("trezor.io",),
    "layerzero": ("layerzero.network",),
    "arbitrum": ("arbitrum.io", "arbitrum.foundation"),
    "optimism": ("optimism.io",),
    "zksync": ("zksync.io", "zksync.dev", "zksync.network"),
    "starknet": ("starknet.io",),
    "jupiter": ("jup.ag",),
    "etherscan": ("etherscan.io",),
    "revoke": ("revoke.cash",),
    "blur": ("blur.io",),
    "lido": ("lido.fi",),
    "aave": ("aave.com",),
    "pancakeswap": ("pancakeswap.finance",),
    "rabby": ("rabby.io",),
    "walletconnect": ("walletconnect.com", "walletconnect.org", "walletconnect.network", "reown.com"),
    "eigenlayer": ("eigenlayer.xyz",),
    "hyperliquid": ("hyperliquid.xyz",),
    "coingecko": ("coingecko.com",),
    "superteam": ("superteam.fun",),
    # Added in 0.4.0 from the names that appear most in public phishing lists.
    "trustwallet": ("trustwallet.com",),
    "kraken": ("kraken.com",),
    "bybit": ("bybit.com",),
    "kucoin": ("kucoin.com",),
    "ethena": ("ethena.fi",),
    "etherfi": ("ether.fi", "etherfi.app", "etherfi.org"),
    "pendle": ("pendle.finance",),
    "raydium": ("raydium.io",),
    "magiceden": ("magiceden.io", "magiceden.dev", "magiceden.us"),
    "pumpfun": ("pump.fun", "pumpfun.com"),
    "berachain": ("berachain.com",),
    "sushiswap": ("sushi.com", "sushiswap.fi", "sushiswap.org"),
    "curvefi": ("curve.fi", "curve.finance"),
    "makerdao": ("makerdao.com",),
    "1inch": ("1inch.io", "1inch.com", "1inch.network"),
    "wormhole": ("wormhole.com", "wormholenetwork.com", "wormholescan.io"),
    "celestia": ("celestia.org",),
    "polymarket": ("polymarket.com",),
    "worldliberty": ("worldlibertyfinancial.com",),
    "chainlink": ("chain.link", "chainlinklabs.com", "chainlinkcommunity.com", "chainlinkecosystem.com"),
    "galxe": ("galxe.com",),
    "zerion": ("zerion.io",),
    "dexscreener": ("dexscreener.com",),
    "dextools": ("dextools.io",),
    "debank": ("debank.com",),
    "linea": ("linea.build", "lineascan.build"),
    "monad": ("monad.xyz", "monad.foundation"),
    "symbiotic": ("symbiotic.fi",),
    "solflare": ("solflare.com",),
    "aerodrome": ("aerodrome.finance",),
    "velodrome": ("velodrome.finance",),
    "morpho": ("morpho.org",),
    "pudgypenguins": ("pudgypenguins.com",),
    "renzo": ("renzoprotocol.com",),
    "altlayer": ("altlayer.io",),
    "exodus": ("exodus.com", "exodus.io"),
    "myetherwallet": ("myetherwallet.com",),
    "robinhood": ("robinhood.com",),
    "tether": ("tether.to", "tether.io"),
}

DISPLAY_NAMES = {
    "1inch": "1inch",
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
    "trustwallet": "Trust Wallet",
    "kucoin": "KuCoin",
    "etherfi": "ether.fi",
    "magiceden": "Magic Eden",
    "pumpfun": "pump.fun",
    "sushiswap": "SushiSwap",
    "curvefi": "Curve",
    "makerdao": "MakerDAO",
    "worldliberty": "World Liberty Financial",
    "dexscreener": "DEX Screener",
    "dextools": "DEXTools",
    "debank": "DeBank",
    "pudgypenguins": "Pudgy Penguins",
    "altlayer": "AltLayer",
    "myetherwallet": "MyEtherWallet",
}


def display_name(brand: str) -> str:
    return DISPLAY_NAMES.get(brand, brand.title())


# Words drainer sites put in their hostnames to rush people. One is enough for a warning.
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
    "migrat",
    "unlock",
    "allocat",
    "presale",
    "whitelist",
    "allowlist",
    "freemint",
)
# Ordinary words that merely contain a bait word.
BAIT_EXCEPTIONS = ("disclaim", "reclaim", "acclaim", "proclaim", "exclaim", "doubleverify", "zkverify", "rewardstyle")

# Words that are normal on their own but, two at a time or on free hosting, are the usual
# makings of a drainer address ("vote-defi.com", "swap-token.pages.dev").
CRYPTO_WORDS = {
    "vote", "voting", "proposal", "proposals", "governance", "mint", "register", "registration", "stake", "staking",
    "swap", "bridge", "wallet", "wallets", "connect", "token", "tokens", "event", "events", "portal", "defi", "web3",
    "crypto", "dapp", "dapps", "launchpad", "launch", "listing", "distribution", "checker", "snapshot", "drop", "drops",
    "earn", "treasury", "coin", "nft", "nfts", "usdt", "usdc", "eth", "btc", "bnb", "sol", "chain", "mainnet", "sync",
    "secure", "support", "recovery", "refund", "official", "enroll", "signup", "login", "auth", "points", "season", "cash",
    "foundation", "protocol", "exchange", "trade", "trading", "moonshot", "multichain", "node", "extension", "resolve",
}  # fmt: skip

# Free hosting where anyone can publish a page in minutes. Around a sixth of the addresses
# on public phishing lists are here, so a wallet prompt on one deserves suspicion.
FREE_HOSTS = {
    "pages.dev", "vercel.app", "netlify.app", "github.io", "gitlab.io", "web.app", "firebaseapp.com", "webflow.io",
    "framer.website", "framer.app", "weebly.com", "wixsite.com", "wixstudio.com", "wixstudio.io", "gitbook.io", "workers.dev",
    "onrender.com", "replit.app", "blogspot.com", "surge.sh", "fleek.co", "on-fleek.app", "godaddysites.com", "glitch.me",
    "herokuapp.com", "wordpress.com", "square.site", "carrd.co", "lovable.app", "r2.dev", "typedream.app", "notion.site",
}  # fmt: skip

# The ones people mostly use for docs, blogs and project pages. On these, being free
# hosting is only a note unless the address also uses crypto wording.
PUBLISHING_HOSTS = {"github.io", "gitlab.io", "gitbook.io", "blogspot.com", "wordpress.com", "notion.site", "carrd.co"}

# Brands that are also ordinary words. These only match as a whole token, so a site like
# "ledgerinsights.com" isn't flagged as imitating Ledger. On their own they're a caution
# ("ledger.swiss"); next to a crypto or bait word they're a danger ("ledger-support.com").
COMMON_WORD_BRANDS = {
    "ledger", "phantom", "optimism", "jupiter", "revoke", "blur", "lido", "kraken", "wormhole", "exodus", "tether",
    "linea", "monad", "symbiotic", "renzo", "morpho", "aerodrome", "velodrome", "celestia", "pendle", "robinhood",
}  # fmt: skip

# Real words and real projects that happen to be one or two letters from a brand name. A
# host made of these isn't a lookalike: "finance.yahoo.com" isn't imitating Binance.
NEAR_MISS_WORDS = {
    "finance", "tremor", "trevor", "rabbit", "rabbi", "tabby", "gabby", "starlet", "fantom", "behance", "otterscan",
    "xterscan", "uniscan", "subscan", "genlayer", "fidget", "ledge", "pledger", "altlayers", "nomad", "gonad", "linear",
    "lineal", "liner", "galaxy", "dextool", "athena", "tethers", "teether", "netherfi", "morph", "morphs", "phantoms",
    "optimise", "optimist", "krakow", "openset", "openspa",
}  # fmt: skip

# Brands whose names are mostly a common ending ("chain", "link", "layer"), where a near
# miss is far more likely to be another real project. These need the exact name.
EXACT_ONLY_BRANDS = {"berachain", "chainlink", "1inch", "altlayer", "pumpfun", "etherfi", "symbiotic", "linea", "monad", "renzo"}

# Block explorers that give each network its own subdomain ("optimism.blockscout.com").
MULTI_BRAND_SITES = {
    "blockscout.com",
    "routescan.io",
    "socialscan.io",
    "github.com",
    "medium.com",
    "coinmarketcap.com",
    "defillama.com",
}

SHORTENERS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "goo.gl",
    "is.gd",
    "cutt.ly",
    "rb.gy",
    "shorturl.at",
    "tiny.cc",
    "wp.me",
    "snip.ly",
}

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


def host_tokens(parsed: ParsedUrl) -> list[str]:
    """The words in a host, ending removed: "app-uniswap.claim.org" gives app, uniswap, claim."""
    ending = next((h for h in FREE_HOSTS if parsed.host.endswith("." + h)), None)
    stem = parsed.host[: -len(ending) - 1] if ending else parsed.host.rpartition(".")[0]
    return [t for t in stem.replace("_", "-").replace(".", "-").split("-") if t]


def free_host(parsed: ParsedUrl) -> str | None:
    return next((h for h in FREE_HOSTS if parsed.host.endswith("." + h)), None)


def has_bait(text: str) -> str | None:
    for word in BAIT_EXCEPTIONS:
        text = text.replace(word, "")
    return next((w for w in BAIT_WORDS if w in text), None)


def imitation(parsed: ParsedUrl) -> tuple[str, Severity] | None:
    """The brand this host imitates and how sure that is, or None.

    Certain (DANGER): the brand's name in a host it doesn't own, or a one-letter slip once
    look-alike characters are undone. Less certain (CAUTION): a looser resemblance, or a
    brand that's also an everyday word with nothing else suspicious around it.
    """
    if official_brand(parsed.host) or parsed.registrable in MULTI_BRAND_SITES:
        return None
    words = host_tokens(parsed)
    tokens = [skeleton(w) for w in words]
    # Hyphens and underscores dropped, so "meta-mask.io" and "uni_swap.org" still match.
    joined = "".join(tokens)
    raw_joined = "".join(words)
    loose: str | None = None
    for brand in OFFICIAL_DOMAINS:
        target = skeleton(brand)
        common = brand in COMMON_WORD_BRANDS
        exact = brand in EXACT_ONLY_BRANDS
        if len(brand) >= 5 and not common and (brand in raw_joined or (not exact and target in joined)):
            return brand, Severity.DANGER
        for word, token in zip(words, tokens, strict=True):
            if token == target or word == brand:
                lure = word != brand or bool(has_bait(parsed.host)) or free_host(parsed) or CRYPTO_WORDS & set(words)
                if not common or lure:
                    return brand, Severity.DANGER
                loose = loose or brand
                continue
            if word in NEAR_MISS_WORDS or token in NEAR_MISS_WORDS or len(brand) < 5 or exact:
                continue
            distance = edit_distance(token, target) if abs(len(token) - len(target)) <= 2 else 9
            if distance == 1 and len(brand) >= 6 and not common:
                return brand, Severity.DANGER
            if distance == 2 and len(brand) >= 9:
                return brand, Severity.DANGER
            if distance == 1 or (distance == 2 and len(brand) >= 7 and not common):
                loose = loose or brand
    return (loose, Severity.CAUTION) if loose else None


def impersonated_brand(parsed: ParsedUrl) -> str | None:
    hit = imitation(parsed)
    return hit[0] if hit else None


def offline_findings(parsed: ParsedUrl) -> list[Finding]:
    """Checks that need no network. Always run."""
    out: list[Finding] = []
    source = "Kestrel link rules"

    hit = imitation(parsed)
    if hit:
        brand, severity = hit
        official = ", ".join(OFFICIAL_DOMAINS[brand])
        if severity is Severity.DANGER:
            title = f"This site imitates {display_name(brand)}"
            detail = f"The address looks like {display_name(brand)} but isn't one of its official sites ({official}). Fake copies of popular apps are the most common way wallets get drained."
        else:
            title = f"The address resembles {display_name(brand)}"
            detail = f"It isn't one of {display_name(brand)}'s official sites ({official}). It may be an unrelated site with a similar name. If you expected {display_name(brand)}, don't use it."
        out.append(Finding(code="url.lookalike", severity=severity, title=title, detail=detail, source=source))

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

    if not official_brand(parsed.host) and parsed.registrable not in MULTI_BRAND_SITES:
        bait = has_bait(parsed.host)
        lures = [w for w in dict.fromkeys(host_tokens(parsed)) if w in CRYPTO_WORDS]
        platform = free_host(parsed)
        if bait:
            out.append(
                Finding(
                    code="url.bait_words",
                    severity=Severity.CAUTION,
                    title="The address uses airdrop or claim bait words",
                    detail=f'Words like "{bait}" in a domain name are a common drainer pattern. Real projects announce claims on their main site.',
                    source=source,
                )
            )
        elif len(lures) >= 2:
            out.append(
                Finding(
                    code="url.lure_words",
                    severity=Severity.CAUTION,
                    title="The address is built from crypto buzzwords",
                    detail=f'It combines "{lures[0]}" and "{lures[1]}". Throwaway drainer sites are often named this way, so make sure you know who runs it.',
                    source=source,
                )
            )
        if platform:
            risky = bool(bait or lures) or platform not in PUBLISHING_HOSTS
            out.append(
                Finding(
                    code="url.free_host",
                    severity=Severity.CAUTION if risky else Severity.INFO,
                    title=f"This page is on free hosting ({platform})",
                    detail="Anyone can publish a page there in minutes without buying a domain. Established crypto apps use their own domain, so don't connect a wallet here unless the project's main site links to it.",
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


def blacklist_finding(parsed: ParsedUrl, blacklist: set[str], name: str = "ScamSniffer") -> Finding | None:
    """Match the host or any parent domain against a known-scam domain list."""
    if official_brand(parsed.host) or parsed.registrable in SHORTENERS:
        return None  # lists sometimes hold a whole shortener because of one bad link
    labels = parsed.host.split(".")
    candidates = {".".join(labels[i:]) for i in range(len(labels) - 1)} | {parsed.ascii_host}
    if candidates & blacklist:
        return Finding(
            code="url.blacklisted",
            severity=Severity.DANGER,
            title="This domain is on a known-scam list",
            detail=f"{name}'s public phishing list includes this domain. People have already reported it.",
            source=f"{name} blacklist",
        )
    return None


def has_own_registration(parsed: ParsedUrl) -> bool:
    """Whether a registration date would say anything about this site's owner."""
    return not (
        official_brand(parsed.host)
        or free_host(parsed)
        or parsed.registrable in SHORTENERS
        or "." not in parsed.registrable
        or ":" in parsed.host
        or parsed.host.replace(".", "").isdigit()
    )


NEW_DOMAIN_DAYS = 60


def age_finding(registered: datetime, now: datetime) -> Finding | None:
    """Drainer sites rarely live long, so a very new domain is worth a warning."""
    days = max(0, (now - registered).days)
    if days >= NEW_DOMAIN_DAYS:
        return None
    when = "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"
    return Finding(
        code="url.new_domain",
        severity=Severity.CAUTION,
        title=f"This domain was registered {when}",
        detail="Most scam sites are only days or weeks old, and scam lists take time to catch up. If this claims to be an established project, it isn't.",
        source="Domain registry (RDAP)",
    )
