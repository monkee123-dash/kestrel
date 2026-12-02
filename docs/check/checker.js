// Kestrel's link checks, running entirely in the browser.
//
// A line-for-line port of src/kestrel/shield/url_check.py. The rule tables come from
// rules.js, which tools/export_web_rules.py generates from the Python code, and
// tests/web/parity.test.mjs checks both give the same findings for every test link.

import { RULES } from "./rules.js";

const SOURCE = "Kestrel link rules";
const SCAMSNIFFER_URL = "https://raw.githubusercontent.com/scamsniffer/scam-database/main/blacklist/domains.json";
const GOPLUS_URL = "https://api.gopluslabs.io/api/v1/phishing_site";

const BRANDS = Object.keys(RULES.OFFICIAL_DOMAINS);
const COMMON_WORD_BRANDS = new Set(RULES.COMMON_WORD_BRANDS);
const NEAR_MISS_WORDS = new Set(RULES.NEAR_MISS_WORDS);
const SHORTENERS = new Set(RULES.SHORTENERS);
const LOW_REPUTATION_TLDS = new Set(RULES.LOW_REPUTATION_TLDS);
const TWO_PART_SUFFIXES = new Set(RULES.TWO_PART_SUFFIXES);

export function displayName(brand) {
  return RULES.DISPLAY_NAMES[brand] ?? brand.charAt(0).toUpperCase() + brand.slice(1);
}

// RFC 3492 punycode decoding, so "xn--" labels can be shown as the letters they render as.
function adapt(delta, numPoints, first) {
  delta = first ? Math.floor(delta / 700) : delta >> 1;
  delta += Math.floor(delta / numPoints);
  let k = 0;
  while (delta > 455) {
    delta = Math.floor(delta / 35);
    k += 36;
  }
  return k + Math.floor((36 * delta) / (delta + 38));
}

export function punycodeDecode(input) {
  const output = [];
  const basic = Math.max(input.lastIndexOf("-"), 0);
  for (let j = 0; j < basic; j++) output.push(input.charCodeAt(j));
  let n = 128;
  let bias = 72;
  let i = 0;
  for (let idx = basic > 0 ? basic + 1 : 0; idx < input.length; ) {
    const oldi = i;
    let w = 1;
    for (let k = 36; ; k += 36) {
      if (idx >= input.length) throw new Error("bad punycode");
      const c = input.charCodeAt(idx++);
      const digit = c - 48 < 10 ? c - 22 : c - 65 < 26 ? c - 65 : c - 97 < 26 ? c - 97 : 36;
      if (digit >= 36) throw new Error("bad punycode");
      i += digit * w;
      const t = k <= bias ? 1 : k >= bias + 26 ? 26 : k - bias;
      if (digit < t) break;
      w *= 36 - t;
    }
    const count = output.length + 1;
    bias = adapt(i - oldi, count, oldi === 0);
    n += Math.floor(i / count);
    i %= count;
    output.splice(i++, 0, n);
  }
  return String.fromCodePoint(...output);
}

function toUnicode(asciiHost) {
  return asciiHost
    .split(".")
    .map((label) => {
      if (!label.startsWith("xn--")) return label;
      try {
        return punycodeDecode(label.slice(4));
      } catch {
        return label;
      }
    })
    .join(".");
}

export function registrableDomain(host) {
  const labels = host.split(".");
  if (labels.length >= 3 && TWO_PART_SUFFIXES.has(labels.slice(-2).join("."))) return labels.slice(-3).join(".");
  return labels.slice(-2).join(".");
}

export function parse(raw) {
  let text = String(raw ?? "").trim();
  if (!text) return null;
  if (!text.includes("://")) text = "https://" + text;
  let url;
  try {
    url = new URL(text);
  } catch {
    return null;
  }
  let asciiHost = url.hostname.toLowerCase().replace(/\.+$/, "");
  if (asciiHost.startsWith("[") && asciiHost.endsWith("]")) asciiHost = asciiHost.slice(1, -1);
  if (!asciiHost) return null;
  const host = toUnicode(asciiHost);
  return {
    raw: raw.trim(),
    scheme: url.protocol.replace(/:$/, "").toLowerCase(),
    host,
    asciiHost,
    registrable: registrableDomain(host),
  };
}

function isOfficial(host, domains) {
  return domains.some((d) => host === d || host.endsWith("." + d));
}

export function officialBrand(host) {
  for (const brand of BRANDS) {
    if (isOfficial(host, RULES.OFFICIAL_DOMAINS[brand])) return brand;
  }
  return null;
}

export function skeleton(text) {
  let base = text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
  base = Array.from(base, (c) => RULES.HOMOGLYPHS[c] ?? c).join("");
  for (const [many, one] of RULES.MULTI_GLYPHS) base = base.split(many).join(one);
  return base;
}

// Optimal string alignment distance (Levenshtein plus adjacent swaps).
export function editDistance(a, b) {
  const rows = [Array.from({ length: b.length + 1 }, (_, j) => j)];
  for (let i = 1; i <= a.length; i++) rows.push([i, ...new Array(b.length).fill(0)]);
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      rows[i][j] = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        rows[i][j] = Math.min(rows[i][j], rows[i - 2][j - 2] + 1);
      }
    }
  }
  return rows[a.length][b.length];
}

export function impersonatedBrand(parsed) {
  if (officialBrand(parsed.host)) return null;
  const labels = parsed.host.split(".").slice(0, -1).map(skeleton);
  const tokens = labels.flatMap((l) => l.replaceAll("_", "-").split("-")).filter(Boolean);
  const joined = tokens.join("");
  for (const brand of BRANDS) {
    if (brand.length >= 5 && !COMMON_WORD_BRANDS.has(brand) && joined.includes(brand)) return brand;
    for (const token of tokens) {
      if (token === brand) return brand;
      if (NEAR_MISS_WORDS.has(token)) continue;
      const limit = brand.length <= 6 ? 1 : 2;
      if (brand.length >= 5 && Math.abs(token.length - brand.length) <= limit && editDistance(token, brand) <= limit) {
        return brand;
      }
    }
  }
  return null;
}

function isIp(host) {
  if (/^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$/.test(host)) return true;
  return host.includes(":") && /^[0-9a-f:.]+$/i.test(host);
}

const finding = (code, severity, title, detail, source = SOURCE) => ({ code, severity, title, detail, source });

export function offlineFindings(parsed) {
  const out = [];
  const brand = impersonatedBrand(parsed);
  if (brand) {
    const official = RULES.OFFICIAL_DOMAINS[brand].join(", ");
    out.push(
      finding(
        "url.lookalike",
        "danger",
        `This site imitates ${displayName(brand)}`,
        `The address looks like ${displayName(brand)} but isn't one of its official sites (${official}). Fake copies of popular apps are the most common way wallets get drained.`,
      ),
    );
  }
  if (parsed.host !== parsed.asciiHost) {
    out.push(
      finding(
        "url.punycode",
        "caution",
        "The address uses look-alike characters",
        `It contains non-English letters that display like normal ones. Its real address is ${parsed.asciiHost}.`,
      ),
    );
  }
  if (!officialBrand(parsed.host)) {
    const hit = RULES.BAIT_WORDS.find((w) => parsed.host.includes(w));
    if (hit) {
      out.push(
        finding(
          "url.bait_words",
          "caution",
          "The address uses airdrop or claim bait words",
          `Words like "${hit}" in a domain name are a common drainer pattern. Real projects announce claims on their main site.`,
        ),
      );
    }
  }
  if (isIp(parsed.host)) {
    out.push(
      finding(
        "url.ip_host",
        "caution",
        "The link points to a raw IP address",
        "Legitimate crypto apps use a domain name. A bare IP address hides who runs the site.",
      ),
    );
  }
  if (SHORTENERS.has(parsed.registrable)) {
    out.push(
      finding(
        "url.shortener",
        "caution",
        "This is a shortened link",
        "A link shortener hides the real destination. Open it in a safe place first, then check the address it leads to.",
      ),
    );
  }
  if (parsed.scheme === "http") {
    out.push(
      finding(
        "url.no_https",
        "caution",
        "The connection isn't encrypted",
        "The link uses http, not https. Never connect a wallet over an unencrypted page.",
      ),
    );
  }
  const tld = parsed.host.split(".").pop();
  if (LOW_REPUTATION_TLDS.has(tld) && !officialBrand(parsed.host)) {
    out.push(
      finding(
        "url.cheap_tld",
        "info",
        `The .${tld} ending is popular with throwaway sites`,
        "This alone proves nothing, but it's worth noting alongside other signs.",
      ),
    );
  }
  return out;
}

export function blacklistFinding(parsed, blacklist) {
  const labels = parsed.host.split(".");
  const candidates = new Set([parsed.asciiHost]);
  for (let i = 0; i < labels.length - 1; i++) candidates.add(labels.slice(i).join("."));
  for (const c of candidates) {
    if (blacklist.has(c)) {
      return finding(
        "url.blacklisted",
        "danger",
        "This domain is on a known-scam list",
        "ScamSniffer's public phishing database lists this domain as a wallet drainer.",
        "ScamSniffer blacklist",
      );
    }
  }
  return null;
}

const RANK = { danger: 3, caution: 2, info: 1 };
const LEAD = {
  danger: "Kestrel found strong signs of a scam.",
  caution: "Kestrel found things worth reading before you sign.",
  safe: "None of the checks raised a flag.",
  unknown: "None of the checks could run, so treat this as unverified.",
};

export function verdict(report) {
  if (report.findings.some((f) => f.severity === "danger")) return "danger";
  if (report.findings.some((f) => f.severity === "caution")) return "caution";
  if (!report.checks.some((c) => c.ran)) return "unknown";
  return "safe";
}

export function sortedFindings(report) {
  return [...report.findings].sort((a, b) => RANK[b.severity] - RANK[a.severity]);
}

export function summarise(report) {
  const v = verdict(report);
  const findings = sortedFindings(report);
  if (!findings.length) {
    if (v === "safe") {
      const ran = report.checks.filter((c) => c.ran).length;
      return `${LEAD[v]} ${ran} check${ran !== 1 ? "s" : ""} ran. That isn't a guarantee: new scams appear daily.`;
    }
    return LEAD[v];
  }
  let top = findings[0].title.replace(/\.$/, "");
  top = top.charAt(0).toLowerCase() + top.slice(1);
  const more = findings.length - 1;
  const tail = more ? `, plus ${more} more point${more !== 1 ? "s" : ""}` : "";
  return `${LEAD[v]} Main issue: ${top}${tail}.`;
}

// The list is a few MB, so it's downloaded once per page visit (per fetch function).
const blacklists = new WeakMap();

function scamSnifferDomains(fetchImpl) {
  if (!blacklists.has(fetchImpl)) {
    const p = fetchImpl(SCAMSNIFFER_URL)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((list) => new Set(list.map((d) => String(d).toLowerCase())))
      .catch((err) => {
        blacklists.delete(fetchImpl);
        throw err;
      });
    blacklists.set(fetchImpl, p);
  }
  return blacklists.get(fetchImpl);
}

const defaultFetch = (...args) => globalThis.fetch(...args);

async function withTimeout(promise, ms) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`no answer within ${ms / 1000} seconds`)), ms);
  });
  try {
    return await Promise.race([promise, timeout]);
  } finally {
    clearTimeout(timer);
  }
}

// Runs every check that can run from a browser. The link goes to ScamSniffer's list
// (downloaded whole, so the link itself never leaves the page) and to GoPlus.
export async function checkLink(raw, { fetchImpl = defaultFetch, timeoutMs = 15000 } = {}) {
  const parsed = parse(raw);
  if (!parsed) throw new Error("That doesn't look like a link.");
  const report = { target: parsed.raw, findings: [], checks: [], facts: {} };
  const add = (f) => {
    if (f && !report.findings.some((x) => x.code === f.code)) report.findings.push(f);
  };
  const stripped = parsed.raw.toLowerCase().replace(/^https?:\/\//, "").replace(/\/+$/, "");
  if (stripped !== parsed.host) report.facts["Domain"] = parsed.host;
  if (parsed.host !== parsed.asciiHost) report.facts["Real address"] = parsed.asciiHost;
  const brand = officialBrand(parsed.host);
  if (brand) report.facts["Official site of"] = displayName(brand);

  offlineFindings(parsed).forEach(add);
  report.checks.push({ name: "Lookalike and bait-word rules", ran: true, note: "" });

  const [list, goplus] = await Promise.allSettled([
    withTimeout(scamSnifferDomains(fetchImpl), timeoutMs),
    withTimeout(
      fetchImpl(`${GOPLUS_URL}?url=${encodeURIComponent(parsed.raw)}`).then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      }),
      timeoutMs,
    ),
  ]);

  if (list.status === "fulfilled") {
    add(blacklistFinding(parsed, list.value));
    report.checks.push({ name: "ScamSniffer blacklist", ran: true, note: `${list.value.size.toLocaleString("en-AU")} known scam domains` });
  } else {
    report.checks.push({ name: "ScamSniffer blacklist", ran: false, note: `Unreachable: ${list.reason.message}` });
  }

  if (goplus.status === "fulfilled" && goplus.value?.code === 1) {
    if (String(goplus.value.result?.phishing_site ?? "") === "1") {
      add(finding("url.goplus_phishing", "danger", "Reported as a phishing site", "GoPlus has this site on its phishing list.", "GoPlus phishing sites"));
    }
    report.checks.push({ name: "GoPlus phishing sites", ran: true, note: "" });
  } else {
    const why = goplus.status === "rejected" ? goplus.reason.message : `answered code ${goplus.value?.code}`;
    report.checks.push({ name: "GoPlus phishing sites", ran: false, note: `Unreachable: ${why}` });
  }

  report.verdict = verdict(report);
  report.summary = summarise(report);
  report.findings = sortedFindings(report);
  return report;
}
