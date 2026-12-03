// The check page: wires the form to checker.js and renders the report.
// Everything untrusted is inserted with textContent, never as HTML.
import { checkLink } from "./checker.js";

const HEADLINE = { danger: "Don't sign", caution: "Read before signing", safe: "No warnings found", unknown: "Couldn't check" };
const ICON = { danger: "!", caution: "!", info: "i" };

const form = document.getElementById("ask");
const input = document.getElementById("link");
const button = document.getElementById("go");
const out = document.getElementById("result");

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  for (const child of children) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function appNotice(what) {
  return el(
    "div",
    { class: "notice" },
    el("p", {}, el("strong", {}, `${what} checks need the Kestrel app.`)),
    el(
      "p",
      {},
      "Checking a token, contract or wallet's approvals needs lookups this page can't make. The free desktop app does them on your own computer. ",
      el("a", { href: out.dataset.download || "../#download" }, "Download Kestrel"),
      ".",
    ),
  );
}

function render(report) {
  const v = report.verdict;
  const facts = Object.entries(report.facts);
  const parts = [
    el(
      "section",
      { class: `verdict v-${v}` },
      el("h2", {}, HEADLINE[v]),
      el("p", {}, report.summary),
      el("p", { class: "target" }, report.target),
    ),
    facts.length ? el("h3", {}, "Details") : null,
    facts.length ? el("dl", { class: "facts" }, ...facts.flatMap(([k, val]) => [el("dt", {}, k), el("dd", {}, val)])) : null,
    report.findings.length ? el("h3", {}, `What Kestrel found (${report.findings.length})`) : null,
    report.findings.length
      ? el(
          "ul",
          { class: "findings" },
          ...report.findings.map((f) =>
            el(
              "li",
              {},
              el("span", { class: `dot ${f.severity}`, "aria-hidden": "true" }, ICON[f.severity]),
              el("div", {}, el("strong", {}, f.title), el("p", {}, f.detail), el("small", {}, `Source: ${f.source}`)),
            ),
          ),
        )
      : null,
    el("h3", {}, `Checks that ran (${report.checks.filter((c) => c.ran).length} of ${report.checks.length})`),
    el(
      "ul",
      { class: "checks" },
      ...report.checks.map((c) =>
        el(
          "li",
          {},
          el("span", { class: c.ran ? "ok" : "skip", "aria-hidden": "true" }, c.ran ? "✓ " : "– "),
          c.name,
          c.note ? el("span", { class: "note" }, `  ${c.note}`) : null,
        ),
      ),
    ),
    v === "safe"
      ? el(
          "div",
          { class: "notice" },
          el(
            "p",
            {},
            "No warnings isn't a guarantee. New scams appear every day, so still check the address bar, and read exactly what your wallet asks you to sign.",
          ),
        )
      : null,
  ];
  out.replaceChildren(...parts.filter(Boolean));
}

async function run(text) {
  const value = text.trim();
  if (!value) return;
  if (/^0x[0-9a-fA-F]{40}$/.test(value)) {
    out.replaceChildren(appNotice("Token and address"));
    return;
  }
  if (/\b(pragma\s+solidity|contract\s+\w+\s*\{|function\s+\w+\s*\()/.test(value)) {
    out.replaceChildren(appNotice("Contract source"));
    return;
  }
  button.disabled = true;
  button.textContent = "Checking…";
  try {
    render(await checkLink(value));
  } catch (err) {
    out.replaceChildren(el("p", { class: "error" }, err.message || "Something went wrong."));
  } finally {
    button.disabled = false;
    button.textContent = "Check";
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  run(input.value);
});

for (const b of document.querySelectorAll("[data-example]")) {
  b.addEventListener("click", () => {
    input.value = b.dataset.example;
    run(input.value);
  });
}

// Resolved from this file, so it works from the homepage and from /check/.
if ("serviceWorker" in navigator && location.protocol === "https:") {
  navigator.serviceWorker.register(new URL("../sw.js", import.meta.url), { scope: new URL("../", import.meta.url) }).catch(() => {});
}
