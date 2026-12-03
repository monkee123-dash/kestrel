// The website's checker must agree with the app's Python rules on every test link.
// Run with: node --test tests/web/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { blacklistFinding, checkLink, impersonatedBrand, offlineFindings, officialBrand, parse, punycodeDecode } from "../../docs/check/checker.js";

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
    assert.deepEqual(offlineFindings(p).map((f) => f.code).sort(), c.codes, "findings");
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

test("full check: blacklist and GoPlus both answer", async () => {
  const fetchImpl = (url) =>
    url.includes("scamsniffer") ? json(["evil-claim.com"]) : json({ code: 1, result: { phishing_site: 1 } });
  const r = await checkLink("https://evil-claim.com", { fetchImpl });
  assert.equal(r.verdict, "danger");
  assert.deepEqual(r.findings.map((f) => f.code).sort(), ["url.bait_words", "url.blacklisted", "url.goplus_phishing"]);
  assert.ok(r.checks.every((c) => c.ran));
});

test("full check: offline sources are reported, never a false all-clear", async () => {
  const fetchImpl = () => Promise.reject(new Error("Failed to fetch"));
  const r = await checkLink("https://example.com", { fetchImpl });
  assert.equal(r.verdict, "safe"); // the offline rules still ran
  assert.deepEqual(r.checks.map((c) => c.ran), [true, false, false]);
  assert.match(r.checks[1].note, /Unreachable/);
});
