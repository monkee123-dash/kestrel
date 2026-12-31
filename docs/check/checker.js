// Kestrel's link checks, running entirely in the browser.
//
// A line-for-line port of src/kestrel/shield/url_check.py and link_model.py. The tables come
// from rules.js and model.js, which tools/export_web_rules.py generates from the Python code, and
// tests/web/parity.test.mjs checks both give the same findings for every test link.

import { MODEL } from "./model.js";
import { RULES } from "./rules.js";
import { day, explain, looksLikeRequest, short } from "./signing.js";

const SOURCE = "Kestrel link rules";
const SCAMSNIFFER_URL = "https://raw.githubusercontent.com/scamsniffer/scam-database/main/blacklist/domains.json";
const METAMASK_URL = "https://raw.githubusercontent.com/MetaMask/eth-phishing-detect/main/src/config.json";
const GOPLUS_URL = "https://api.gopluslabs.io/api/v1";
const RDAP_URL = "https://rdap.org/domain";

const BRANDS = Object.keys(RULES.OFFICIAL_DOMAINS);
const COMMON_WORD_BRANDS = new Set(RULES.COMMON_WORD_BRANDS);
const NEAR_MISS_WORDS = new Set(RULES.NEAR_MISS_WORDS);
const EXACT_ONLY_BRANDS = new Set(RULES.EXACT_ONLY_BRANDS);
const MULTI_BRAND_SITES = new Set(RULES.MULTI_BRAND_SITES);
const CRYPTO_WORDS = new Set(RULES.CRYPTO_WORDS);
const PUBLISHING_HOSTS = new Set(RULES.PUBLISHING_HOSTS);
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

export function freeHost(parsed) {
  return RULES.FREE_HOSTS.find((h) => parsed.host.endsWith("." + h)) ?? null;
}

function hostTokens(parsed) {
  const ending = freeHost(parsed);
  const stem = parsed.host.slice(0, ending ? -ending.length - 1 : Math.max(parsed.host.lastIndexOf("."), 0));
  return stem.split(/[-_.]/).filter(Boolean);
}

function hasBait(text) {
  for (const word of RULES.BAIT_EXCEPTIONS) text = text.split(word).join("");
  return RULES.BAIT_WORDS.find((w) => text.includes(w)) ?? null;
}

// The brand a host imitates and how sure that is: [brand, "danger" | "caution"], or null.
export function imitation(parsed) {
  if (officialBrand(parsed.host) || MULTI_BRAND_SITES.has(parsed.registrable)) return null;
  const words = hostTokens(parsed);
  const tokens = words.map(skeleton);
  const joined = tokens.join("");
  const rawJoined = words.join("");
  let loose = null;
  for (const brand of BRANDS) {
    const target = skeleton(brand);
    const common = COMMON_WORD_BRANDS.has(brand);
    const exact = EXACT_ONLY_BRANDS.has(brand);
    if (brand.length >= 5 && !common && (rawJoined.includes(brand) || (!exact && joined.includes(target)))) return [brand, "danger"];
    for (let i = 0; i < words.length; i++) {
      const word = words[i];
      const token = tokens[i];
      if (token === target || word === brand) {
        const lure = word !== brand || hasBait(parsed.host) || freeHost(parsed) || words.some((w) => CRYPTO_WORDS.has(w));
        if (!common || lure) return [brand, "danger"];
        loose ??= brand;
        continue;
      }
      if (NEAR_MISS_WORDS.has(word) || NEAR_MISS_WORDS.has(token) || brand.length < 5 || exact) continue;
      const distance = Math.abs(token.length - target.length) <= 2 ? editDistance(token, target) : 9;
      if (distance === 1 && brand.length >= 6 && !common) return [brand, "danger"];
      if (distance === 2 && brand.length >= 9) return [brand, "danger"];
      if (distance === 1 || (distance === 2 && brand.length >= 7 && !common)) loose ??= brand;
    }
  }
  return loose ? [loose, "caution"] : null;
}

export function impersonatedBrand(parsed) {
  return imitation(parsed)?.[0] ?? null;
}

function isIp(host) {
  if (/^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$/.test(host)) return true;
  return host.includes(":") && /^[0-9a-f:.]+$/i.test(host);
}

const finding = (code, severity, title, detail, source = SOURCE) => ({ code, severity, title, detail, source });

export function offlineFindings(parsed) {
  const out = [];
  const hit = imitation(parsed);
  if (hit) {
    const [brand, severity] = hit;
    const who = displayName(brand);
    const official = RULES.OFFICIAL_DOMAINS[brand].join(", ");
    out.push(
      severity === "danger"
        ? finding(
            "url.lookalike",
            "danger",
            `This site imitates ${who}`,
            `The address looks like ${who} but isn't one of its official sites (${official}). Fake copies of popular apps are the most common way wallets get drained.`,
          )
        : finding(
            "url.lookalike",
            "caution",
            `The address resembles ${who}`,
            `It isn't one of ${who}'s official sites (${official}). It may be an unrelated site with a similar name. If you expected ${who}, don't use it.`,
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
  if (!officialBrand(parsed.host) && !MULTI_BRAND_SITES.has(parsed.registrable)) {
    const bait = hasBait(parsed.host);
    const lures = [...new Set(hostTokens(parsed))].filter((w) => CRYPTO_WORDS.has(w));
    const platform = freeHost(parsed);
    if (bait) {
      out.push(
        finding(
          "url.bait_words",
          "caution",
          "The address uses airdrop or claim bait words",
          `Words like "${bait}" in a domain name are a common drainer pattern. Real projects announce claims on their main site.`,
        ),
      );
    } else if (lures.length >= 2) {
      out.push(
        finding(
          "url.lure_words",
          "caution",
          "The address is built from crypto buzzwords",
          `It combines "${lures[0]}" and "${lures[1]}". Throwaway drainer sites are often named this way, so make sure you know who runs it.`,
        ),
      );
    }
    if (platform) {
      const risky = bait || lures.length || !PUBLISHING_HOSTS.has(platform);
      out.push(
        finding(
          "url.free_host",
          risky ? "caution" : "info",
          `This page is on free hosting (${platform})`,
          "Anyone can publish a page there in minutes without buying a domain. Established crypto apps use their own domain, so don't connect a wallet here unless the project's main site links to it.",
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

// The trained model from src/kestrel/shield/link_model.py: how much an address is written
// like reported scam ones. It only ever adds a caution.
function fnv1a(text) {
  let value = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) value = Math.imul(value ^ text.charCodeAt(i), 0x01000193);
  return value >>> 0;
}

function modelFeatures(parsed) {
  const host = parsed.asciiHost.replace(/^www\./, "");
  const ending = freeHost(parsed) ?? host.slice(host.lastIndexOf(".") + 1);
  const name = host.slice(0, Math.max(host.length - ending.length - 1, 0));
  if (!name) return null;
  const count = (pattern) => (name.match(pattern) ?? []).length;
  const digits = count(/[0-9]/g);
  const hyphens = count(/-/g);
  const run = Math.max(0, ...(name.match(/[bcdfghjklmnpqrstvwxz]+/g) ?? []).map((m) => m.length));
  const plain = name.replace(/[0-9]/g, "0");
  const words = plain.split(/[-_.]/).filter(Boolean);
  const length = Math.min(name.length, 40);
  const shape = [
    `e:${ending}`,
    `l:${Math.floor(length / 2)}`,
    `h:${Math.min(hyphens, 5)}`,
    `d:${Math.min(digits, 8)}`,
    `n:${Math.min(count(/\./g), 4)}`,
    `c:${Math.min(run, 8)}`,
    `ed:${ending}:${Math.min(digits, 3)}`,
    `eh:${ending}:${Math.min(hyphens, 3)}`,
    `ld:${Math.floor(length / 4)}:${Math.min(digits, 4)}`,
    `k:${Math.min(words.length, 6)}`,
  ];
  const pieces = new Set(words.map((w) => `w:${w}`));
  for (let i = 1; i < words.length; i++) pieces.add(`b:${words[i - 1]}-${words[i]}`);
  const marked = `^${plain}$`;
  for (const size of [3, 4, 5]) {
    for (let i = 0; i + size <= marked.length; i++) pieces.add(marked.slice(i, i + size));
  }
  return [shape, pieces];
}

let modelWeights;

export function modelScore(parsed) {
  if (
    officialBrand(parsed.host) ||
    MULTI_BRAND_SITES.has(parsed.registrable) ||
    SHORTENERS.has(parsed.registrable) ||
    MODEL.KNOWN_REAL.includes(parsed.registrable) ||
    !parsed.host.includes(".") ||
    parsed.host.includes(":") ||
    /^[\d.]+$/.test(parsed.host)
  ) {
    return null;
  }
  const found = modelFeatures(parsed);
  if (!found) return null;
  modelWeights ??= Int8Array.from(atob(MODEL.WEIGHTS), (c) => c.charCodeAt(0));
  const total = (names) => names.reduce((sum, n) => sum + modelWeights[fnv1a(n) & (modelWeights.length - 1)], 0);
  const [shape, pieces] = found;
  return MODEL.BIAS + total(shape) + total([...pieces]) / Math.sqrt(pieces.size);
}

export function modelFinding(parsed) {
  const score = modelScore(parsed);
  if (score === null || score <= MODEL.THRESHOLD) return null;
  return finding(
    "url.model",
    "caution",
    "The address is written like known scam sites",
    "Kestrel's trained model compared it with hundreds of thousands of reported scam addresses. It only reads the address, not the page, and it's sometimes wrong about real sites, so make sure you know who runs this one.",
    MODEL.NAME,
  );
}

export function blacklistFinding(parsed, blacklist, name = "ScamSniffer") {
  // Lists sometimes hold a whole shortener because of one bad link.
  if (officialBrand(parsed.host) || SHORTENERS.has(parsed.registrable)) return null;
  const labels = parsed.host.split(".");
  const candidates = new Set([parsed.asciiHost]);
  for (let i = 0; i < labels.length - 1; i++) candidates.add(labels.slice(i).join("."));
  for (const c of candidates) {
    if (blacklist.has(c)) {
      return finding(
        "url.blacklisted",
        "danger",
        "This domain is on a known-scam list",
        `${name}'s public phishing list includes this domain. People have already reported it.`,
        `${name} blacklist`,
      );
    }
  }
  return null;
}

// Whether a registration date would say anything about this site's owner.
export function hasOwnRegistration(parsed) {
  return !(
    officialBrand(parsed.host) ||
    freeHost(parsed) ||
    SHORTENERS.has(parsed.registrable) ||
    !parsed.registrable.includes(".") ||
    parsed.host.includes(":") ||
    /^[\d.]+$/.test(parsed.host)
  );
}

export function ageFinding(registered, now) {
  const days = Math.max(0, Math.floor((now - registered) / 86400000));
  if (days >= RULES.NEW_DOMAIN_DAYS) return null;
  const when = days === 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
  return finding(
    "url.new_domain",
    "caution",
    `This domain was registered ${when}`,
    "Most scam sites are only days or weeks old, and scam lists take time to catch up. If this claims to be an established project, it isn't.",
    "Domain registry (RDAP)",
  );
}

const RANK = { danger: 3, caution: 2, info: 1 };
const LEAD = {
  danger: "Kestrel found strong signs of a scam.",
  caution: "Kestrel found things worth reading before you sign.",
  safe: "None of the checks raised a flag.",
  unknown: "The databases couldn't be reached, so treat this as unverified.",
};

export function verdict(report) {
  if (report.findings.some((f) => f.severity === "danger")) return "danger";
  if (report.findings.some((f) => f.severity === "caution")) return "caution";
  // Most scam addresses look ordinary, so the local rules alone can't clear a link.
  const ran = report.checks.filter((c) => c.ran);
  if (!ran.length || (report.kind === "url" && ran.every((c) => c.local))) return "unknown";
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
  const more = findings.length - 1;
  if (report.kind === "request") {
    return `${findings[0].title}.` + (more ? ` Kestrel found ${more} more point${more !== 1 ? "s" : ""}, listed below.` : "");
  }
  if (v === "unknown") return LEAD[v];
  let top = findings[0].title.replace(/\.$/, "");
  top = top.charAt(0).toLowerCase() + top.slice(1);
  const tail = more ? `, plus ${more} more point${more !== 1 ? "s" : ""}` : "";
  return `${LEAD[v]} Main issue: ${top}${tail}.`;
}

// Each list is a few MB, so it's downloaded once per page visit (per fetch function).
const lists = new WeakMap();

function scamList(fetchImpl, url, read) {
  if (!lists.has(fetchImpl)) lists.set(fetchImpl, new Map());
  const mine = lists.get(fetchImpl);
  if (!mine.has(url)) {
    const p = getJson(fetchImpl, url)
      .then((body) => {
        const rows = read(body);
        if (!Array.isArray(rows) || !rows.length) throw new Error("empty list");
        return new Set(rows.map((d) => String(d).toLowerCase()));
      })
      .catch((err) => {
        mine.delete(url);
        throw err;
      });
    mine.set(url, p);
  }
  return mine.get(url);
}

async function getJson(fetchImpl, url) {
  const r = await fetchImpl(url);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

async function goplus(fetchImpl, path) {
  const body = await getJson(fetchImpl, `${GOPLUS_URL}/${path}`);
  if (body?.code !== 1) throw new Error(`answered code ${body?.code}`);
  return body.result ?? {};
}

async function registeredOn(fetchImpl, parsed) {
  const response = await fetchImpl(`${RDAP_URL}/${registrableDomain(parsed.asciiHost)}`);
  // rdap.org redirects to the registry it knows. A 404 with no redirect means it knows none.
  if (response.status === 404) throw new Error(response.redirected ? "the registry has no record of this domain" : "this registry doesn't publish dates");
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const record = await response.json();
  const when = Date.parse(record.events?.find((e) => e.eventAction === "registration")?.eventDate);
  if (Number.isNaN(when)) throw new Error("no registration date");
  return when;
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

function reporter(target, kind) {
  const report = { target, kind, findings: [], checks: [], facts: {} };
  return {
    report,
    add(f) {
      if (f && !report.findings.some((x) => x.code === f.code)) report.findings.push(f);
    },
    // Records a look-up that settled: a result to read, or why it didn't run.
    settle(name, outcome, read, local = false) {
      if (outcome.status === "fulfilled") {
        report.checks.push({ name, ran: true, note: read(outcome.value) ?? "", local });
      } else {
        report.checks.push({ name, ran: false, note: `No answer: ${outcome.reason.message}`, local });
      }
    },
    finish() {
      report.verdict = verdict(report);
      report.summary = summarise(report);
      report.findings = sortedFindings(report);
      return report;
    },
  };
}

const listNote = (list) => `${list.size.toLocaleString("en-AU")} known scam domains`;

// Runs every check that can run from a browser. The scam lists are downloaded whole, so
// the link isn't sent to them. The link does go to GoPlus, and its domain to its registry.
export async function checkLink(raw, { fetchImpl = defaultFetch, timeoutMs = 15000, now = Date.now() } = {}) {
  const parsed = parse(raw);
  if (!parsed) throw new Error("That doesn't look like a link.");
  const { report, add, settle, finish } = reporter(parsed.raw, "url");
  const stripped = parsed.raw.toLowerCase().replace(/^https?:\/\//, "").replace(/\/+$/, "");
  if (stripped !== parsed.host) report.facts["Domain"] = parsed.host;
  if (parsed.host !== parsed.asciiHost) report.facts["Real address"] = parsed.asciiHost;
  const brand = officialBrand(parsed.host);
  if (brand) report.facts["Official site of"] = displayName(brand);

  offlineFindings(parsed).forEach(add);
  report.checks.push({ name: "Lookalike and bait-word rules", ran: true, note: "", local: true });
  add(modelFinding(parsed));
  report.checks.push({ name: MODEL.NAME, ran: true, note: "", local: true });

  const limit = (p) => withTimeout(p, timeoutMs);
  const [sniffer, metamask, site, age] = await Promise.allSettled([
    limit(scamList(fetchImpl, SCAMSNIFFER_URL, (body) => body)),
    limit(scamList(fetchImpl, METAMASK_URL, (body) => body?.blacklist)),
    limit(goplus(fetchImpl, `phishing_site?url=${encodeURIComponent(parsed.raw)}`)),
    hasOwnRegistration(parsed) ? limit(registeredOn(fetchImpl, parsed)) : null,
  ]);

  settle("ScamSniffer blacklist", sniffer, (list) => {
    add(blacklistFinding(parsed, list));
    return listNote(list);
  });
  settle("MetaMask blacklist", metamask, (list) => {
    add(blacklistFinding(parsed, list, "MetaMask"));
    return listNote(list);
  });
  settle("GoPlus phishing sites", site, (result) => {
    if (String(result.phishing_site ?? "") === "1") {
      add(finding("url.goplus_phishing", "danger", "Reported as a phishing site", "GoPlus has this site on its phishing list.", "GoPlus phishing sites"));
    }
  });
  if (hasOwnRegistration(parsed)) {
    settle(
      "Domain age",
      age,
      (when) => {
        report.facts["Registered"] = day(BigInt(Math.floor(when / 1000)));
        add(ageFinding(when, now));
      },
      true,
    );
  }
  return finish();
}

// Explains a signing request, then asks GoPlus about whoever would gain from it.
export async function checkRequest(raw, { fetchImpl = defaultFetch, timeoutMs = 15000, now = Date.now() } = {}) {
  const what = explain(raw, Math.floor(now / 1000));
  const { report, add, settle, finish } = reporter(what.title, "request");
  report.facts = what.facts;
  what.findings.forEach(add);
  report.checks.push({ name: "Signing request rules", ran: true, note: "", local: true });
  if (what.signInDomain) {
    const site = await checkLink(what.signInDomain, { fetchImpl, timeoutMs, now });
    site.findings.forEach(add);
    report.checks.push(...site.checks);
  }
  if (what.counterparties.length) {
    const chain = encodeURIComponent(what.chainId ?? "1");
    const look = (a) => goplus(fetchImpl, `address_security/${a}?chain_id=${chain}`);
    const [reputation] = await Promise.allSettled([withTimeout(Promise.all(what.counterparties.slice(0, 5).map(look)), timeoutMs)]);
    settle("GoPlus address security", reputation, (answers) => {
      answers.forEach((info, i) => {
        const bad = RULES.SIGNING.ADDRESS_DANGER.filter(([key]) => String(info[key] ?? "").trim() === "1");
        for (const [key, title] of bad) {
          add(finding(`address.${key}`, "danger", title, "Security databases tie this address to theft or crime. Don't send to it or approve it.", "GoPlus address security"));
        }
        if (what.grantsAccess && String(info.contract_address) === "0") {
          add(
            finding(
              "sign.to_personal_wallet",
              "danger",
              "Access would go to a personal wallet, not an app",
              `${short(what.counterparties[i])} has no contract code. Real apps ask for access for a contract, never for someone's own wallet.`,
              "GoPlus address security",
            ),
          );
        }
      });
    });
  }
  return finish();
}

const WORDS = /^[a-z]{3,8}$/;
const BASE58 = /^[1-9A-HJ-NP-Za-km-z]+$/;

// Why this text must not be checked: it could be a recovery phrase or a private key.
export function secretWarning(text) {
  const t = text.trim();
  const words = t.split(/\s+/);
  if ([12, 15, 18, 21, 24].includes(words.length) && words.every((w) => WORDS.test(w))) {
    return "That looks like a recovery phrase. Kestrel hasn't saved or sent it. Never paste it anywhere, and if a website asked you for it, move your funds to a new wallet now.";
  }
  if (/^(0x)?[0-9a-fA-F]{64}$/.test(t) || (t.length >= 86 && t.length <= 90 && BASE58.test(t))) {
    return "That's either a transaction or a private key, and Kestrel can't tell which. It hasn't been saved or sent. Never paste a private key anywhere.";
  }
  return null;
}

export function check(text, options) {
  return looksLikeRequest(text) ? checkRequest(text, options) : checkLink(text, options);
}
