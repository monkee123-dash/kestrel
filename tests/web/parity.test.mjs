// The website's checker must agree with the app's Python rules on every test link.
// Run with: node --test tests/web/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import {
  ageFinding,
  blacklistFinding,
  check,
  checkLink,
  hasOwnRegistration,
  impersonatedBrand,
  modelFinding,
  modelScore,
  offlineFindings,
  officialBrand,
  parse,
  punycodeDecode,
  secretWarning,
} from "../../docs/check/checker.js";
import { explain, looksLikeRequest, NotASigningRequest } from "../../docs/check/signing.js";

const cases = JSON.parse(readFileSync(new URL("./url_cases.json", import.meta.url), "utf8"));

for (const c of cases) {
  test(`same result as the app: ${c.link}`, () => {
    const p = parse(c.link);
    assert.ok(p, "parsed");
    assert.equal(p.host, c.host, "host");
    assert.equal(p.asciiHost, c.ascii_host, "ascii host");
    assert.equal(p.registrable, c.registrable, "registrable domain");
    assert.equal(officialBrand(p.host), c.official, "official brand");
    assert.equal(impersonatedBrand(p), c.imitates, "imitated brand");
    assert.equal(hasOwnRegistration(p), c.own_registration, "own registration");
    assert.deepEqual(offlineFindings(p).map((f) => [f.code, f.severity, f.title, f.detail]), c.findings, "findings");
    assert.equal(modelScore(p), c.model_score, "model score");
    const likeness = modelFinding(p);
    assert.deepEqual(likeness && [likeness.code, likeness.severity, likeness.title, likeness.detail], c.model_finding, "model finding");
  });
}

test("punycode decodes the RFC 3492 samples", () => {
  assert.equal(punycodeDecode("mnchen-3ya"), "münchen");
  assert.equal(punycodeDecode("80ak6aa92e"), "аррӏе");
});

test("blacklist matches the host or a parent domain", () => {
  const list = new Set(["claim-drop.xyz"]);
  assert.equal(blacklistFinding(parse("https://app.claim-drop.xyz/x"), list).code, "url.blacklisted");
  assert.equal(blacklistFinding(parse("https://claim-drop.xyz.example.com"), list), null);
});

test("not a link", () => {
  assert.equal(parse("   "), null);
  assert.equal(parse("http://exa mple.com"), null);
});

const json = (body, ok = true, status = 200) => Promise.resolve({ ok, status, json: () => Promise.resolve(body) });

// Stands in for every source a check uses. A missing answer means that source is down.
const web = (answers) => (url) => {
  const key = Object.keys(answers).find((k) => url.includes(k));
  return key ? json(answers[key]) : Promise.reject(new Error("Failed to fetch"));
};
const registered = (eventDate) => ({ events: [{ eventAction: "registration", eventDate }] });
const NOW = Date.parse("2026-12-25T00:00:00Z");
const clean = {
  scamsniffer: ["other.net"],
  MetaMask: { blacklist: ["other.net"] },
  phishing_site: { code: 1, result: { phishing_site: 0 } },
  "rdap.org": registered("2019-03-04T00:00:00Z"),
};

test("full check: a listed domain", async () => {
  const fetchImpl = web({ ...clean, scamsniffer: ["evil-claim.com"], phishing_site: { code: 1, result: { phishing_site: 1 } } });
  const r = await checkLink("https://evil-claim.com", { fetchImpl, now: NOW });
  assert.equal(r.verdict, "danger");
  assert.deepEqual(r.findings.map((f) => f.code).sort(), ["url.bait_words", "url.blacklisted", "url.goplus_phishing", "url.model"]);
  assert.ok(r.checks.every((c) => c.ran));
});

test("full check: an old, unlisted domain is clean and shows its age", async () => {
  const r = await checkLink("https://example-site.com", { fetchImpl: web(clean), now: NOW });
  assert.equal(r.verdict, "safe");
  assert.equal(r.facts["Registered"], "4 Mar 2019");
});

test("full check: MetaMask's list counts on its own", async () => {
  const fetchImpl = web({ ...clean, MetaMask: { blacklist: ["quiet-one.net"] } });
  assert.equal((await checkLink("app.quiet-one.net", { fetchImpl, now: NOW })).verdict, "danger");
});

test("full check: a new domain is a warning", async () => {
  const fetchImpl = web({ ...clean, "rdap.org": registered("2026-12-20T00:00:00Z") });
  const r = await checkLink("example-site.com", { fetchImpl, now: NOW });
  assert.equal(r.verdict, "caution");
  assert.equal(r.findings[0].title, "This domain was registered 5 days ago");
  assert.equal(ageFinding(NOW - 61 * 86400000, NOW), null);
});

test("full check: with every source down it says so, never an all-clear", async () => {
  const fetchImpl = web({});
  const r = await checkLink("https://example-site.com", { fetchImpl });
  assert.equal(r.verdict, "unknown");
  assert.deepEqual(r.checks.map((c) => c.ran), [true, true, false, false, false, false]);
  assert.match(r.checks[2].note, /No answer/);
  assert.equal((await checkLink("uniswap-airdrop-claim.com", { fetchImpl })).verdict, "danger");
});

test("secrets are refused before any look-up", () => {
  assert.match(secretWarning("legal winner thank year wave sausage worth useful legal winner thank yellow"), /recovery phrase/);
  assert.match(secretWarning("0x" + "ab".repeat(32)), /private key/);
  assert.equal(secretWarning("uniswap.org"), null);
});

// --- Signing requests ---

const signing = JSON.parse(readFileSync(new URL("./signing_cases.json", import.meta.url), "utf8"));

for (const c of signing.cases) {
  test(`same explanation as the app: ${c.name}`, () => {
    assert.ok(looksLikeRequest(c.request));
    const out = explain(c.request, signing.now);
    assert.equal(out.title, c.title);
    assert.deepEqual(out.facts, c.facts);
    assert.equal(out.chainId, c.chain_id);
    assert.deepEqual(out.counterparties, c.counterparties);
    assert.equal(out.grantsAccess, c.grants_access);
    assert.deepEqual(out.findings.map((f) => [f.code, f.severity, f.title, f.detail]), c.findings);
  });
}

test("unreadable requests are refused, not guessed", () => {
  for (const text of signing.unreadable) assert.throws(() => explain(text, signing.now), NotASigningRequest);
});

test("big unquoted numbers keep every digit", () => {
  const huge = (2n ** 256n - 1n).toString();
  const request = `{"primaryType":"Permit","domain":{},"message":{"spender":"0x${"9".repeat(40)}","value":${huge},"deadline":${huge}}}`;
  assert.equal(explain(request, signing.now).findings[0].code, "sign.permit_drain");
});

test("full check: access for a personal wallet is danger", async () => {
  const request = signing.cases.find((c) => c.name === "bare approve call data").request;
  const answer = (contract_address) => web({ address_security: { code: 1, result: { contract_address } } });
  assert.equal((await check(request, { fetchImpl: answer("1") })).verdict, "caution");
  assert.equal((await check(request, { fetchImpl: answer("0") })).verdict, "danger");
});
