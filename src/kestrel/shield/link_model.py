"""A small model trained to recognise scam site addresses by how they're written.

The fixed rules in ``url_check`` need a brand name or a bait word. Plenty of scam
addresses have neither ("season-hyperfoundation.xyz"), so this model learned what
reported ones tend to look like: letter patterns, words, endings, digits and hyphens.

It is logistic regression over hashed features, trained by ``tools/train_link_model.py``.
It runs on the user's computer, sends nothing anywhere and reads only the address, never
the page. It can be wrong, so it can only ever add a caution. "Don't sign" always comes
from the fixed rules and the scam databases.

docs/check/checker.js has the same arithmetic. Weights are whole numbers, so both give
exactly the same score.
"""

from __future__ import annotations

import base64
import math
import re
from array import array
from functools import lru_cache

from kestrel.shield import link_model_weights as trained
from kestrel.shield import url_check
from kestrel.shield.models import Finding, Severity

NAME = "Trained scam-address model"

# Well-known real sites the model wrongly warned about when it was tested.
KNOWN_REAL = {"mantle.xyz", "lorenzo-protocol.xyz", "dymension.xyz", "gobob.xyz"}

_CONSONANTS = re.compile(r"[bcdfghjklmnpqrstvwxz]+")


def fnv1a(text: str) -> int:
    """32-bit FNV-1a, chosen because it's a few lines in both Python and JavaScript."""
    value = 0x811C9DC5
    for byte in text.encode("ascii"):
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return value


def features(parsed: url_check.ParsedUrl) -> tuple[list[str], set[str]] | None:
    """What the model sees: facts about the address's shape, and the pieces of its name."""
    host = parsed.ascii_host.removeprefix("www.")
    if not host.isascii():
        return None
    ending = url_check.free_host(parsed) or host.rpartition(".")[2]
    name = host[: -len(ending) - 1]
    if not name:
        return None
    digits = sum(c.isdigit() for c in name)
    hyphens = name.count("-")
    run = max((len(m) for m in _CONSONANTS.findall(name)), default=0)
    # Digits all become 0, so "claim-v2" and "claim-v7" look the same.
    plain = re.sub(r"[0-9]", "0", name)
    words = [w for w in re.split(r"[-_.]", plain) if w]
    shape = [
        f"e:{ending}",
        f"l:{min(len(name), 40) // 2}",
        f"h:{min(hyphens, 5)}",
        f"d:{min(digits, 8)}",
        f"n:{min(name.count('.'), 4)}",
        f"c:{min(run, 8)}",
        f"ed:{ending}:{min(digits, 3)}",
        f"eh:{ending}:{min(hyphens, 3)}",
        f"ld:{min(len(name), 40) // 4}:{min(digits, 4)}",
        f"k:{min(len(words), 6)}",
    ]
    marked = f"^{plain}$"
    pieces = {f"w:{w}" for w in words} | {f"b:{a}-{b}" for a, b in zip(words, words[1:], strict=False)}
    for size in (3, 4, 5):
        pieces.update(marked[i : i + size] for i in range(len(marked) - size + 1))
    return shape, pieces


@lru_cache(maxsize=1)
def _weights() -> array[int]:
    return array("b", base64.b64decode(trained.WEIGHTS))


def applies(parsed: url_check.ParsedUrl) -> bool:
    """Whether the address itself says anything about who runs the site."""
    return not (
        url_check.official_brand(parsed.host)
        or parsed.registrable in url_check.MULTI_BRAND_SITES
        or parsed.registrable in url_check.SHORTENERS
        or parsed.registrable in KNOWN_REAL
        or "." not in parsed.host
        or ":" in parsed.host
        or parsed.host.replace(".", "").isdigit()
    )


def score(parsed: url_check.ParsedUrl) -> float | None:
    """Higher means more like reported scam addresses. None if the model doesn't apply."""
    found = features(parsed) if applies(parsed) else None
    if found is None:
        return None
    shape, pieces = found
    weights = _weights()
    mask = len(weights) - 1
    fixed = sum(weights[fnv1a(f) & mask] for f in shape)
    varied = sum(weights[fnv1a(f) & mask] for f in pieces)
    return trained.BIAS + fixed + varied / math.sqrt(len(pieces))


def finding(parsed: url_check.ParsedUrl) -> Finding | None:
    value = score(parsed)
    if value is None or value <= trained.THRESHOLD:
        return None
    return Finding(
        code="url.model",
        severity=Severity.CAUTION,
        title="The address is written like known scam sites",
        detail="Kestrel's trained model compared it with hundreds of thousands of reported scam addresses. It only reads the address, not the page, and it's sometimes wrong about real sites, so make sure you know who runs this one.",
        source=NAME,
    )
