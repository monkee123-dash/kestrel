"""Train the scam-address model and measure it on scams reported after its training data.

    pip install -e ".[train]"
    python tools/train_link_model.py            # download data, train, report, write the weights
    python tools/train_link_model.py --dry-run  # the same without writing anything

Then run tools/export_web_rules.py so the website gets the same model.

The test is meant to be hard to fool:

- Scams are split by the day they were first listed. The model trains on scams listed
  before VALID_FROM, its warning level is chosen on those from VALID_FROM to TEST_FROM, and
  it is measured on those from TEST_FROM on. A domain that was listed before a period
  started is left out of that period.
- Real sites are split by a hash of their domain: 70% train, 10% choose the warning level,
  20% test.

The lists are downloaded into a cache folder and never added to the repository.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import random
import re
import sys
import tarfile
import zipfile
from array import array
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from multiprocessing import Pool
from pathlib import Path

import httpx
import numpy as np
import scipy.sparse as sp
from sklearn.linear_model import SGDClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kestrel.shield import link_model, url_check  # noqa: E402

OUT = ROOT / "src" / "kestrel" / "shield" / "link_model_weights.py"
RAW = "https://raw.githubusercontent.com"
ARCHIVE = f"{RAW}/scamsniffer/scam-database/main/blacklist/archive"
ARCHIVE_START = date(2022, 5, 31)
FILES = {
    "scamsniffer.json": f"{RAW}/scamsniffer/scam-database/main/blacklist/domains.json",
    "metamask.json": f"{RAW}/MetaMask/eth-phishing-detect/main/src/config.json",
    "tranco.txt": f"{RAW}/MetaMask/eth-phishing-detect/main/test/resources/tranco.txt",
    "coinmarketcap.txt": f"{RAW}/MetaMask/eth-phishing-detect/main/test/resources/coinmarketcap.txt",
    "coingecko.txt": f"{RAW}/MetaMask/eth-phishing-detect/main/test/resources/coingecko.txt",
    "snaps.txt": f"{RAW}/MetaMask/eth-phishing-detect/main/test/resources/snapsregistry.txt",
    "eth-tokens.json": f"{RAW}/MyEtherWallet/ethereum-lists/master/dist/tokens/eth/tokens-eth.json",
    "bsc-tokens.json": f"{RAW}/MyEtherWallet/ethereum-lists/master/dist/tokens/bsc/tokens-bsc.json",
    "solana-tokens.json": f"{RAW}/solana-labs/token-list/main/src/tokens/solana.tokenlist.json",
    "phishfort-real.json": f"{RAW}/phishfort/phishfort-lists/master/whitelists/domains.json",
    "cryptoscamdb-real.yaml": f"{RAW}/CryptoScamDB/whitelist/master/data/urls.yaml",
    "chains.tgz": "https://registry.npmjs.org/eth-chainlist/-/eth-chainlist-0.0.901.tgz",
    "umbrella.zip": "https://s3-us-west-1.amazonaws.com/umbrella-static/top-1m.csv.zip",
}

VALID_FROM = "2026-08-01"
TEST_FROM = "2026-10-01"

BITS = 15  # 32,768 weights of one byte each
RECENT = "2025-06-01"  # scams listed since then count more, because the wording changes
OLD_WEIGHT = 1 / 60
CRYPTO_WEIGHT = 15.0  # a false alarm on a real crypto site is the mistake that matters most
FREE_HOST_WEIGHT = 20.0
ALPHA = 1e-6
EPOCHS = 20

# How many real sites may get a new warning, on the sites kept aside for choosing the level.
MAX_CRYPTO = 0.01
MAX_ORDINARY = 0.005

# Sites where anyone can post, so an address there isn't a project's own site.
SHARED = re.compile(
    r"(^|\.)(github\.com|medium\.com|twitter\.com|x\.com|t\.me|discord\.(gg|com)|facebook\.com|google\.com|youtube\.com|"
    r"bit\.ly|linkedin\.com|telegram\.(me|org)|instagram\.com|reddit\.com)$"
)
URL = re.compile(r"https?://[^\s'\"]+")


def download(cache: Path) -> None:
    (cache / "archive").mkdir(parents=True, exist_ok=True)
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    days = [ARCHIVE_START + timedelta(days=i) for i in range((yesterday - ARCHIVE_START).days + 1)]
    jobs = [(url, cache / name) for name, url in FILES.items()]
    jobs += [(f"{ARCHIVE}/{day}.json", cache / "archive" / f"{day}.json") for day in days]
    with httpx.Client(timeout=120, follow_redirects=True) as client:

        def fetch(job: tuple[str, Path]) -> None:
            url, path = job
            if path.exists():
                return
            response = client.get(url)
            if response.status_code == 404 and path.parent.name == "archive":
                return  # nothing was listed that day
            response.raise_for_status()
            path.write_bytes(response.content)

        with ThreadPoolExecutor(12) as pool:
            list(pool.map(fetch, jobs))


def clean(raw: object) -> tuple[str, str] | None:
    """The host as the model sees it, and what identifies its owner."""
    text = str(raw).strip().strip("'\"")
    if not text or " " in text:
        return None
    try:
        parsed = url_check.parse(text)
    except ValueError:
        return None
    if not parsed or "." not in parsed.host or not re.fullmatch(r"[a-z0-9._-]+", parsed.ascii_host):
        return None
    if re.fullmatch(r"[\d.]+", parsed.host):
        return None
    host = parsed.ascii_host.removeprefix("www.")
    return host, host if url_check.free_host(parsed) else url_check.registrable_domain(host)


def rules_warn(host: str) -> int:
    """What the fixed rules alone say: 2 danger, 1 caution, 0 nothing."""
    parsed = url_check.parse(host)
    assert parsed is not None
    found = {f.severity.value for f in url_check.offline_findings(parsed)}
    return 2 if "danger" in found else 1 if "caution" in found else 0


def hashed(host: str) -> tuple[list[int], list[int]]:
    parsed = url_check.parse(host)
    found = link_model.features(parsed) if parsed else None
    if found is None:
        return [], []
    mask = (1 << BITS) - 1
    return [link_model.fnv1a(f) & mask for f in found[0]], [link_model.fnv1a(f) & mask for f in found[1]]


def matrix(hosts: list[str], pool: Pool) -> sp.csr_matrix:  # type: ignore[valid-type]
    columns, values, ends = array("i"), array("f"), array("q", [0])
    for shape, pieces in pool.imap(hashed, hosts, 2000):  # type: ignore[attr-defined]
        columns.extend(shape)
        columns.extend(pieces)
        values.extend([1.0] * len(shape))
        values.extend([1 / max(1, len(pieces)) ** 0.5] * len(pieces))
        ends.append(len(columns))
    out = sp.csr_matrix(
        (np.array(values, dtype=np.float32), np.array(columns, dtype=np.int32), np.array(ends)), shape=(len(hosts), 1 << BITS)
    )
    out.sum_duplicates()
    return out


def bucket(owner: str) -> int:
    return int(hashlib.sha256(owner.encode()).hexdigest()[:8], 16) % 100


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache", type=Path, default=ROOT / ".train-cache")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    cache: Path = args.cache
    download(cache)

    def text(name: str) -> str:
        return (cache / name).read_text(encoding="utf-8")

    with zipfile.ZipFile(cache / "umbrella.zip") as z:
        umbrella = [line.split(",")[1] for line in z.read(z.namelist()[0]).decode().split()]
    with tarfile.open(fileobj=io.BytesIO((cache / "chains.tgz").read_bytes())) as t:
        member = t.extractfile("package/data/chain.js")
        assert member is not None
        chains = re.findall(r"(?:infoURL|url): '(https?://[^']+)'", member.read().decode())
    metamask = json.loads(text("metamask.json"))
    token_sites = [t.get("website") or "" for name in ("eth-tokens.json", "bsc-tokens.json") for t in json.loads(text(name))]
    crypto_raw = [
        *token_sites,
        *chains,
        *metamask["whitelist"],
        *json.loads(text("phishfort-real.json")),
        *URL.findall(text("cryptoscamdb-real.yaml")),
        *URL.findall(text("solana-tokens.json")),
        *(line for name in ("coinmarketcap.txt", "coingecko.txt", "snaps.txt") for line in text(name).split()),
    ]
    # (what to parse, the day it was listed). No date means it can't count as new.
    scams_raw = [
        (d, p.stem) for p in sorted((cache / "archive").glob("*.json")) for d in json.loads(p.read_text())["domains"]
    ] + [(d, "") for d in [*json.loads(text("scamsniffer.json")), *metamask["blacklist"]]]

    with Pool() as pool:

        def owners(rows: Iterable[object]) -> dict[str, str]:
            return dict(r for r in pool.imap(clean, rows, 2000) if r)

        listed: dict[str, str] = {}
        owner: dict[str, str] = {}
        for (_, day), row in zip(scams_raw, pool.imap(clean, (d for d, _ in scams_raw), 2000), strict=True):
            if row:
                owner[row[0]] = row[1]
                listed.setdefault(row[0], day)
        # A domain in the full list but not the daily files is older than they are, or too new to have one.
        earliest: dict[str, str] = {}
        for host, day in listed.items():
            earliest[owner[host]] = min(earliest.get(owner[host], "9"), day)

        tranco, popular, crypto = owners(text("tranco.txt").split()), owners(umbrella), owners(crypto_raw)

        def real(rows: dict[str, str]) -> dict[str, str]:
            return {h: o for h, o in rows.items() if h not in listed and o not in earliest}

        def free(host: str) -> bool:
            parsed = url_check.parse(host)
            return bool(parsed and url_check.free_host(parsed))

        crypto = {h: o for h, o in real(crypto).items() if not SHARED.search(h)}
        ordinary = {h: o for h, o in real(tranco).items() if h not in crypto}
        ordinary |= {o: o for h, o in real(popular).items() if o not in crypto and not free(h)}
        hosted = {h: o for h, o in real(popular).items() if h not in crypto and free(h)}

        def part(rows: dict[str, str], keep: Callable[[int], bool]) -> list[str]:
            return sorted(h for h, o in rows.items() if keep(bucket(o)))

        def fresh(start: str, end: str) -> list[str]:
            return sorted(h for h, day in listed.items() if start <= day < end and earliest[owner[h]] >= start)

        rng = random.Random(0)
        # A scam page on a popular site says nothing about that site's address.
        busy = set(tranco.values())
        scams = [h for h, day in sorted(listed.items()) if "" < day < VALID_FROM and (owner[h] not in busy or free(h))]
        rows = [(h, 1, OLD_WEIGHT if listed[h] < RECENT else 1.0) for h in scams]
        for group, weight in ((crypto, CRYPTO_WEIGHT), (ordinary, 1.0), (hosted, FREE_HOST_WEIGHT)):
            rows += [(h, 0, weight) for h in part(group, lambda b: b >= 30)]
        rng.shuffle(rows)
        y = np.array([r[1] for r in rows])
        weight = np.array([r[2] for r in rows])
        for label in (0, 1):  # both sides count the same overall
            weight[y == label] *= len(y) / 2 / weight[y == label].sum()

        tests: dict[str, list[str]] = {}
        for name, low, high in (("valid", 0, 10), ("test", 10, 30)):
            tests[f"crypto {name}"] = part(crypto, lambda b, lo=low, hi=high: lo <= b < hi)  # type: ignore[misc]
            tests[f"ordinary {name}"] = part(ordinary, lambda b, lo=low, hi=high: lo <= b < hi)  # type: ignore[misc]
        tests["ordinary test"] = rng.sample(tests["ordinary test"], 20000)
        tests["scams valid"], tests["scams test"] = fresh(VALID_FROM, TEST_FROM), fresh(TEST_FROM, "9")

        print(f"Training on {int(y.sum()):,} scam addresses and {int((y == 0).sum()):,} real ones")
        x = matrix([r[0] for r in rows], pool)
        model = SGDClassifier(loss="log_loss", alpha=ALPHA, max_iter=EPOCHS, tol=None, average=True, random_state=0)
        model.fit(x, y, sample_weight=weight)

        # One byte per weight. A handful of outliers are clipped to keep detail in the rest.
        scale = float(np.quantile(np.abs(model.coef_[0]), 0.9995)) / 127
        weights = np.clip(np.round(model.coef_[0] / scale), -127, 127).astype(np.int8)
        bias = round(float(model.intercept_[0]) / scale, 3)
        scores = {k: matrix(v, pool) @ weights.astype(float) + bias for k, v in tests.items()}
        threshold = round(
            float(
                max(np.quantile(scores["crypto valid"], 1 - MAX_CRYPTO), np.quantile(scores["ordinary valid"], 1 - MAX_ORDINARY))
            ),
            1,
        )

        for name, hosts in tests.items():
            rules = np.array(pool.map(rules_warn, hosts, 200))
            hit = scores[name] > threshold
            print(
                f"{name:15} {len(hosts):6,} sites: rules {np.mean(rules > 0):6.2%} ({np.mean(rules == 2):.2%} danger), "
                f"model {hit.mean():6.2%}, together {np.mean(hit | (rules > 0)):6.2%}"
            )

    if args.dry_run:
        return 0
    OUT.write_text(
        '"""Generated by tools/train_link_model.py. Don\'t edit by hand."""\n\n'
        f"BIAS = {bias}\n"
        f"THRESHOLD = {threshold}\n"
        "# One signed byte per weight, base64 encoded.\n"
        f'WEIGHTS = "{base64.b64encode(weights.tobytes()).decode()}"\n',
        encoding="utf-8",
    )
    print(f"Wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
