// Explains what a wallet is being asked to sign, entirely in the browser.
//
// A port of src/kestrel/shield/signing.py. Its tables come from rules.js, which
// tools/export_web_rules.py generates from the Python code, and
// tests/web/signing.test.mjs checks both give the same answer, word for word.

import { RULES } from "./rules.js";

const SOURCE = "Kestrel signing rules";
const { KNOWN_CONTRACTS, TOKENS, BAIT_FUNCTIONS, HARMLESS_FUNCTIONS, ARGUMENTS } = RULES.SIGNING;
const SAFE_BATCHERS = new Set(RULES.SIGNING.SAFE_BATCHERS);
const ETHER = new Set(RULES.SIGNING.ETHER);
const UNLIMITED = 2n ** 159n;
const FOREVER = 2n ** 63n;
const YEAR = 366n * 86400n;
const ZERO = "0x" + "0".repeat(40);
const MAX_DEPTH = 4;
const SIGN_IN = /^\s*(\S+) wants you to sign in with your (?:Ethereum|Solana) account/i;
const CALLDATA = /^0x[0-9a-fA-F]{8,}$/;
const ADDRESS = /^0x[0-9a-f]{40}$/;

export class NotASigningRequest extends Error {}

class Explanation {
  constructor() {
    this.findings = [];
    this.facts = {};
    this.counterparties = [];
    this.chainId = null;
    this.signInDomain = null;
    this.grantsAccess = false;
    this.title = "Signing request";
  }
  add(code, severity, title, detail) {
    let unique = code;
    for (let n = 2; this.findings.some((f) => f.code === unique); n++) unique = `${code}.${n}`;
    this.findings.push({ code: unique, severity, title, detail, source: SOURCE });
  }
  meet(address) {
    if (ADDRESS.test(address) && address !== ZERO && !known(address) && !this.counterparties.includes(address)) {
      this.counterparties.push(address);
    }
  }
  fact(key, value) {
    if (!Object.hasOwn(this.facts, key)) this.facts[key] = value;
  }
}

const known = (a) => (Object.hasOwn(KNOWN_CONTRACTS, a) ? KNOWN_CONTRACTS[a] : null);
const token = (a) => (Object.hasOwn(TOKENS, a) ? TOKENS[a] : null);

// --- Small readers ---

function int(value) {
  if (value === null || value === undefined || value === "") return 0n;
  try {
    if (typeof value === "boolean") return value ? 1n : 0n;
    if (typeof value === "number") {
      const n = BigInt(Math.trunc(value));
      if (n >= 0n) return n;
    } else if (typeof value === "string" && /^\s*(0[xX][0-9a-fA-F]+|\d+)\s*$/.test(value)) return BigInt(value.trim());
  } catch {
    // falls through to the error below
  }
  throw new NotASigningRequest(`Kestrel can't read the number “${String(value).slice(0, 40)}” in this request, so don't sign it on trust.`);
}

function amount(value) {
  if (value === null || value === undefined || value === "") {
    throw new NotASigningRequest("This request doesn't say how much it can take, so don't sign it on trust.");
  }
  return int(value);
}

const addr = (value) => {
  const text = String(value || "").trim().toLowerCase();
  return ADDRESS.test(text) ? text : "";
};
const isObj = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const obj = (x) => (isObj(x) ? x : {});
const items = (x) => (Array.isArray(x) ? x : []);
const orOne = (x) => (items(x).length ? x : [x]);

export const short = (a) => (a ? `${a.slice(0, 6)}…${a.slice(-4)}` : "an unreadable address");
const name = (a) => known(a) || short(a);
const labelled = (a) => (known(a) ? `${known(a)} (${a})` : a);
const plural = (n) => (n !== 1 ? "s" : "");
const commas = (n) => n.toLocaleString("en-US");

function tokenName(address, fallback = "") {
  if (token(address)) return token(address)[0];
  return fallback || (address ? `token ${short(address)}` : "tokens");
}

function units(raw, decimals) {
  const base = 10n ** BigInt(decimals);
  const tail = decimals ? String(raw % base).padStart(decimals, "0").replace(/0+$/, "").slice(0, 6).replace(/0+$/, "") : "";
  return commas(raw / base) + (tail ? `.${tail}` : "");
}

function amountText(raw, address, fallback = "") {
  if (raw >= UNLIMITED) return `an unlimited amount of ${tokenName(address, fallback)}`;
  if (token(address)) return `${units(raw, token(address)[1])} ${token(address)[0]}`;
  return `${commas(raw)} base units of ${tokenName(address, fallback)}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export function day(ts) {
  if (ts >= 32503680000n) return "never";
  const d = new Date(Number(ts) * 1000);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

// --- What each kind of request does ---

function approval(out, spender, address, raw, { fallback = "", expires = null, signed, now }) {
  const what = tokenName(address, fallback);
  out.fact("Token", token(address) || !address ? what : fallback ? `${what} (${address})` : address);
  out.fact("Who gets access", labelled(spender));
  if (raw === 0n) {
    out.add("sign.revoke", "info", `Removes ${name(spender)}'s access to your ${what}`, "This sets the permission to zero.");
    return;
  }
  out.grantsAccess = true;
  out.meet(spender);
  const unlimited = raw >= UNLIMITED;
  out.fact("Amount", unlimited ? "Unlimited" : amountText(raw, address, fallback));
  if (expires !== null) out.fact("Access ends", day(expires));
  const how = signed
    ? "This is a signature, not a transaction, so it costs no gas and won't show in your wallet's history, but it's just as binding."
    : "It stays in place until you revoke it.";
  if (known(spender) && !unlimited) {
    out.add(
      "sign.approval_known",
      "info",
      `Lets ${name(spender)} use ${amountText(raw, address, fallback)}`,
      `${name(spender)} is a contract Kestrel recognises, and the amount is limited. ${how}`,
    );
  } else if (known(spender)) {
    out.add(
      "sign.approval_known_unlimited",
      "caution",
      `Gives ${name(spender)} unlimited access to your ${what}`,
      `${name(spender)} is a contract Kestrel recognises and apps often ask for this, but a set amount is safer. ${how}`,
    );
  } else if (unlimited && signed && expires !== null && expires - now > YEAR) {
    out.add(
      "sign.permit_drain",
      "danger",
      `Signs away all your ${what}, with no real end date`,
      `${short(spender)} could take all the ${what} you have now or later. Honest apps ask for access that ends within days. This is the pattern wallet drainers use. ${how}`,
    );
  } else if (unlimited) {
    out.add(
      "sign.approval_unlimited",
      "caution",
      `Lets ${short(spender)} take all your ${what}`,
      `Kestrel doesn't recognise this address, and the amount is unlimited. Only go on if you know which app it belongs to. ${how}`,
    );
  } else {
    out.add(
      "sign.approval",
      "caution",
      `Lets ${short(spender)} take ${amountText(raw, address, fallback)}`,
      `Kestrel doesn't recognise this address. Check the app and the amount match what you meant to do. ${how}`,
    );
  }
}

function collectionApproval(out, operator, collection, granted) {
  out.fact("Collection", collection || "Unknown");
  out.fact("Who gets access", labelled(operator));
  if (!granted) {
    out.add("sign.revoke", "info", `Removes ${name(operator)}'s access to this collection`, "This turns the permission off.");
    return;
  }
  out.grantsAccess = true;
  out.meet(operator);
  if (known(operator)) {
    out.add(
      "sign.nft_all_known",
      "caution",
      `Lets ${name(operator)} move every NFT you own in this collection`,
      "Marketplaces need this to sell for you. It covers the whole collection, including NFTs you add later, until you revoke it.",
    );
  } else {
    out.add(
      "sign.nft_all",
      "danger",
      "Hands over every NFT you own in this collection",
      `${short(operator)} could move all of them, now or later. Kestrel doesn't recognise it as a marketplace. Minting or claiming never needs this.`,
    );
  }
}

function moves(out, title, to) {
  out.fact("Goes to", labelled(to));
  out.meet(to);
  out.add(
    "sign.transfer",
    "caution",
    title,
    "This takes assets out of your wallet and can't be undone. If you expected to receive something, it's a scam.",
  );
}

function call(out, to, data, value, now, depth = 0) {
  const body = data.toLowerCase().replace(/^0x/, "");
  const selector = body.slice(0, 8);
  const args = body.slice(8);
  const chunk = (i) => args.slice(64 * i, 64 * (i + 1));
  const word = (i) => (/^[0-9a-f]{64}$/.test(chunk(i)) ? BigInt("0x" + chunk(i)) : 0n);
  const address = (i) => (chunk(i).length === 64 ? "0x" + chunk(i).slice(24) : "");

  if (value > 0n) out.fact("Sends", `${units(value, 18)} of the network's coin`);
  if (!selector) {
    if (value > 0n) moves(out, `Sends ${units(value, 18)} of the network's coin to ${name(to)}`, to);
    else out.add("sign.empty", "info", "Sends nothing", "An empty transaction. It only costs gas.");
    return;
  }

  if (args.length < 64 * (Object.hasOwn(ARGUMENTS, selector) ? ARGUMENTS[selector] : 0)) {
    unknownCall(out, to, selector); // cut short, so its arguments can't be trusted
  } else if (["095ea7b3", "39509351", "d73dd623"].includes(selector)) {
    approval(out, address(0), to, word(1), { signed: false, now });
  } else if (selector === "87517c45") {
    approval(out, address(1), address(0), word(2), { expires: word(3), signed: false, now });
  } else if (selector === "d505accf") {
    approval(out, address(1), to, word(2), { expires: word(3), signed: false, now });
  } else if (selector === "8fcbaf0c") {
    approval(out, address(1), to, word(4) ? UNLIMITED : 0n, { expires: word(3) || FOREVER, signed: false, now });
  } else if (selector === "a22cb465") {
    collectionApproval(out, address(0), to, word(1) !== 0n);
  } else if (selector === "a9059cbb") {
    moves(out, `Sends ${amountText(word(1), to)} to ${name(address(0))}`, address(0));
  } else if (["23b872dd", "42842e0e", "b88d4fde", "f242432a", "2eb2c2d6"].includes(selector)) {
    out.fact("Contract", to || "Unknown");
    moves(out, `Moves tokens or NFTs from ${short(address(0))} to ${name(address(1))}`, address(1));
  } else if (selector === "f2fde38b") {
    out.meet(address(0));
    out.add(
      "sign.ownership",
      "danger",
      `Gives control of a contract to ${short(address(0))}`,
      "The new owner takes over completely. Only sign this if you run the contract and meant to hand it over.",
    );
  } else if (selector === "3659cfe6" || selector === "4f1ef286") {
    out.add(
      "sign.upgrade",
      "danger",
      "Replaces a contract's code",
      `The contract would run new code from ${short(address(0))}. Only its developers should ever see this request.`,
    );
  } else if ((selector === "ac9650d8" || selector === "5ae401dc") && depth < MAX_DEPTH) {
    const calls = bytesArray(args, selector === "ac9650d8" ? 0 : 1);
    out.fact("Steps", String(calls.length));
    const before = out.findings.length;
    for (const inner of calls) call(out, to, inner, 0n, now, depth + 1);
    if (out.findings.length === before) unknownCall(out, to, selector);
  } else if (Object.hasOwn(BAIT_FUNCTIONS, selector) && value > 0n) {
    out.meet(to);
    out.add(
      "sign.fake_claim",
      "danger",
      `Pays ${units(value, 18)} of the network's coin to a “${BAIT_FUNCTIONS[selector]}” function`,
      "It's named like a claim or a security step, but what it does is take your money. A real claim sends to you.",
    );
  } else if (Object.hasOwn(HARMLESS_FUNCTIONS, selector)) {
    out.add(
      "sign.wrap",
      "info",
      `Calls ${HARMLESS_FUNCTIONS[selector]} on ${name(to)}`,
      "Usually wraps or unwraps the network's coin. Make sure the contract is the one you expect.",
    );
    out.meet(to);
  } else {
    unknownCall(out, to, selector);
  }
}

function unknownCall(out, to, selector) {
  const named = Object.hasOwn(BAIT_FUNCTIONS, selector) ? BAIT_FUNCTIONS[selector] : null;
  const label = named || `0x${selector}`;
  out.meet(to);
  if (known(to) && !named) {
    out.add(
      "sign.known_app",
      "info",
      `Uses ${name(to)}`,
      `Kestrel recognises the contract but can't read the details of this function (${label}). Check the amounts your wallet shows.`,
    );
  } else {
    out.add(
      "sign.unknown_call",
      "caution",
      `Runs a function Kestrel can't read (${label})`,
      "It could do anything the contract allows. Check your wallet's preview shows only the changes you expect.",
    );
  }
}

function bytesArray(args, index) {
  const at = (pos) => {
    const n = parseInt(args.slice(pos, pos + 64), 16);
    if (!Number.isSafeInteger(n)) throw new RangeError();
    return n;
  };
  try {
    const start = at(64 * index) * 2;
    const count = at(start);
    if (count > 100) return [];
    const base = start + 64;
    const out = [];
    for (let i = 0; i < count; i++) {
      const pos = base + at(base + 64 * i) * 2;
      const size = at(pos) * 2;
      const chunk = args.slice(pos + 64, pos + 64 + size);
      if (chunk.length !== size) return [];
      out.push(chunk);
    }
    return out;
  } catch {
    return [];
  }
}

const unknownTyped = (out, kind) =>
  out.add(
    "sign.unknown_typed",
    "caution",
    `Kestrel doesn't know the request type “${kind.slice(0, 60)}”`,
    "It may be harmless, but signatures can move assets. Read every field, and only sign on a site you trust.",
  );

function typed(out, data, now) {
  const domain = obj(data.domain);
  const msg = obj(data.message);
  const kind = String(data.primaryType || "");
  const contract = addr(domain.verifyingContract);
  const app = String(domain.name || "").slice(0, 60);
  if (domain.chainId !== undefined && domain.chainId !== null) out.chainId = String(int(domain.chainId));
  out.title = `${kind.slice(0, 60) || "Typed data"} signature`;
  if (app) out.fact("Request names itself", app);

  if (kind === "Permit") {
    const spender = addr(msg.spender);
    if ("allowed" in msg) {
      const allowed = ["true", "1"].includes(String(msg.allowed).toLowerCase());
      approval(out, spender, contract, allowed ? UNLIMITED : 0n, { fallback: app, expires: int(msg.expiry) || FOREVER, signed: true, now });
    } else {
      approval(out, spender, contract, amount(msg.value), { fallback: app, expires: int(msg.deadline), signed: true, now });
    }
  } else if (kind === "PermitSingle" || kind === "PermitBatch") {
    for (const d of orOne(msg.details)) {
      const item = obj(d);
      approval(out, addr(msg.spender), addr(item.token), amount(item.amount), { expires: int(item.expiration), signed: true, now });
    }
  } else if (kind.startsWith("Permit") && "permitted" in msg) {
    for (const d of orOne(msg.permitted)) {
      const item = obj(d);
      approval(out, addr(msg.spender), addr(item.token), amount(item.amount), { expires: int(msg.deadline), signed: true, now });
    }
  } else if (kind === "OrderComponents" || (kind === "BulkOrder" && "tree" in msg)) {
    for (const order of kind === "OrderComponents" ? [msg] : leaves(msg.tree)) seaport(out, order);
  } else if (kind === "SafeTx") {
    safe(out, msg, now);
  } else if (kind.startsWith("HyperliquidTransaction:")) {
    hyperliquid(out, kind.slice(kind.indexOf(":") + 1), msg);
  } else if (kind === "Delegation") {
    out.grantsAccess = true;
    out.meet(addr(msg.delegate));
    out.add(
      "sign.delegation",
      "danger",
      `Lets ${short(addr(msg.delegate))} act as your wallet`,
      "A delegation can allow spending without asking you again. Only sign it if you set up this permission yourself.",
    );
  } else {
    out.meet(contract);
    unknownTyped(out, kind);
  }
}

function leaves(tree) {
  if (Array.isArray(tree)) return tree.slice(0, 64).flatMap(leaves);
  const order = obj(tree);
  return ["", ZERO].includes(addr(order.offerer)) ? [] : [order];
}

function low(item) {
  const a = int(item.startAmount);
  const b = int("endAmount" in item ? item.endAmount : item.startAmount);
  return a < b ? a : b;
}

function seaport(out, order) {
  const me = addr(order.offerer);
  const offer = items(order.offer).map(obj);
  const mine = items(order.consideration).map(obj).filter((x) => addr(x.recipient) === me && low(x) > 0n);
  const nfts = offer.filter((x) => int(x.itemType) >= 2n);
  const giving = nfts.length ? `${nfts.length} NFT${plural(nfts.length)}` : "tokens";
  out.fact("You give", giving);
  const isEther = (x) => int(x.itemType) === 0n || ETHER.has(addr(x.token));
  const paid = mine.filter(isEther).reduce((sum, x) => sum + low(x), 0n);
  const others = mine.filter((x) => !isEther(x));
  if (offer.length && !mine.length) {
    out.fact("You get", "Nothing");
    out.add(
      "sign.order_free",
      "danger",
      `Gives away ${giving} for nothing`,
      "This marketplace order pays you nothing back. Whoever holds your signature can take the items at once. It's a common way NFTs are stolen.",
    );
  } else if (nfts.length && !others.length && paid < 10n ** 15n) {
    out.fact("You get", `${units(paid, 18)} ETH`);
    out.add(
      "sign.order_cheap",
      "danger",
      `Sells ${giving} for almost nothing`,
      `You'd receive ${units(paid, 18)} ETH. Whoever holds your signature can complete the sale at once.`,
    );
  } else {
    const gets = paid ? `${units(paid, 18)} ETH` : "";
    const extra = others.length ? `${others.length} other item${plural(others.length)}` : "";
    const total = [gets, extra].filter(Boolean).join(" and ") || "nothing";
    out.fact("You get", total);
    out.add(
      "sign.order",
      "caution",
      `Offers ${giving} for ${total}`,
      "Anyone can complete this order while it's open. Check the price is what you meant.",
    );
  }
}

function safe(out, msg, now) {
  const to = addr(msg.to);
  out.fact("Safe calls", labelled(to));
  if (int(msg.operation) === 1n && !SAFE_BATCHERS.has(to)) {
    out.meet(to);
    out.add(
      "sign.safe_delegatecall",
      "danger",
      "Lets another contract take over your Safe",
      `This runs ${short(to)}'s code as if it were your Safe (a delegatecall), so it can change the owners or empty it. The 2025 Bybit theft used this.`,
    );
    return;
  }
  if (SAFE_BATCHERS.has(to)) {
    out.add(
      "sign.safe_batch",
      "caution",
      "Runs a batch of actions from your Safe",
      "Kestrel can't list each step inside the batch. Check every one in the Safe app before you sign.",
    );
    return;
  }
  call(out, to, String(msg.data || "0x"), int(msg.value), now);
}

function hyperliquid(out, action, msg) {
  const dest = addr(msg.destination) || addr(msg.agentAddress);
  out.meet(dest);
  if (action === "ApproveAgent") {
    out.grantsAccess = true;
    out.add(
      "sign.hl_agent",
      "caution",
      `Lets ${short(dest)} trade on your Hyperliquid account`,
      "The Hyperliquid app asks for this when you turn on trading. Anywhere else, it hands your positions to a stranger.",
    );
  } else if (dest) {
    out.add(
      "sign.transfer",
      "caution",
      `Sends ${String(msg.amount || "funds").slice(0, 40)} from your Hyperliquid account to ${short(dest)}`,
      "This takes assets out of your account and can't be undone. If you expected to receive something, it's a scam.",
    );
  } else {
    unknownTyped(out, action);
  }
}

function message(out, raw) {
  let text = raw;
  if (CALLDATA.test(text) && text.length % 2 === 0) {
    const bytes = Uint8Array.from(text.slice(2).match(/../g), (h) => parseInt(h, 16));
    if (bytes.length === 32) return blind(out);
    text = new TextDecoder().decode(bytes);
  }
  out.title = "Message signature";
  const m = SIGN_IN.exec(text);
  if (m) {
    out.signInDomain = m[1];
    out.fact("Signs in to", m[1]);
    out.add(
      "sign.login",
      "info",
      `Signs you in to ${m[1]}`,
      "A sign-in message proves the wallet is yours. It can't move assets. Make sure that's the site you're on.",
    );
  } else {
    out.add(
      "sign.message",
      "info",
      "Signs a plain text message",
      "Plain text can't move tokens by itself. Read it, and don't sign if it agrees to something you didn't intend.",
    );
  }
}

function blind(out) {
  out.add(
    "sign.blind",
    "danger",
    "Asks you to sign something you can't read",
    "This is a bare hash, which could be a payment or an approval in disguise. Honest apps show what you're signing.",
  );
}

function transaction(out, tx, now) {
  out.title = "Transaction";
  if (tx.chainId !== undefined && tx.chainId !== null) out.chainId = String(int(tx.chainId));
  const handed = items(tx.authorizationList);
  if (handed.length || int(tx.type) === 4n) {
    const target = addr(obj(handed[0]).address);
    out.meet(target);
    out.add(
      "sign.delegate_wallet",
      "danger",
      "Hands control of your whole wallet to a contract",
      `It makes your wallet run ${short(target)}'s code (EIP-7702), which can move everything you own. Only your wallet's own settings should ever ask for this, never a website.`,
    );
  }
  const to = addr(tx.to);
  const data = String(tx.data || tx.input || "0x");
  if (!to && data.length > 10) {
    out.add("sign.deploy", "caution", "Creates a new contract", "Only developers need this. A claim or a mint never does.");
    return;
  }
  out.fact("Calls", labelled(to) || "Unknown");
  call(out, to, data, int(tx.value), now);
}

// --- Reading whatever was pasted ---

// JSON.parse rounds big whole numbers, which would misread an amount, so quote them first.
function load(text) {
  try {
    return JSON.parse(text.replace(/"(?:[^"\\]|\\.)*"|-?\d{16,}(?![\d.eE])/g, (m) => (m[0] === '"' ? m : `"${m}"`)));
  } catch {
    return null;
  }
}

const isTyped = (x) => isObj(x) && "primaryType" in x && isObj(x.message);
const isTx = (x) => isObj(x) && ["to", "data", "input"].some((k) => k in x) && !("primaryType" in x);

export function looksLikeRequest(text) {
  const t = text.trim();
  if (SIGN_IN.test(t)) return true;
  if (CALLDATA.test(t)) return t.length % 2 === 0 && t.length !== 42 && t.length !== 66;
  return (t[0] === "{" || t[0] === "[") && load(t) !== null;
}

export function explain(text, now = Math.floor(Date.now() / 1000)) {
  const clock = BigInt(now);
  const out = new Explanation();
  const t = text.trim();
  if (SIGN_IN.test(t)) {
    message(out, t);
    return out;
  }
  if (CALLDATA.test(t)) {
    out.title = "Call data";
    call(out, "", t, 0n, clock);
    return out;
  }
  explainJson(out, load(t), clock);
  if (!out.findings.length) {
    throw new NotASigningRequest(
      "That JSON isn't a signing request Kestrel can read. Paste the typed data, transaction or call data your wallet shows.",
    );
  }
  return out;
}

function explainJson(out, data, now) {
  if (isObj(data) && "method" in data && "params" in data) {
    const method = String(data.method);
    const params = orOne(data.params);
    if (method === "eth_sign") return blind(out);
    if (method === "personal_sign") {
      return message(out, params.find((p) => typeof p === "string" && !ADDRESS.test(p.toLowerCase())) ?? "");
    }
    if (method === "wallet_sendCalls") {
      const batch = obj(params[0]);
      if (batch.chainId !== undefined && batch.chainId !== null) out.chainId = String(int(batch.chainId));
      out.title = "Batch of transactions";
      const calls = items(batch.calls).filter(isObj);
      out.fact("Steps", String(calls.length));
      for (const c of calls.slice(0, 100)) call(out, addr(c.to), String(c.data || "0x"), int(c.value), now);
      return;
    }
    data = params;
  }
  const options = (Array.isArray(data) ? data : [data]).map((x) => (typeof x === "string" && x.trimStart()[0] === "{" ? load(x) : x));
  const request = options.find(isTyped);
  if (request) return typed(out, request, now);
  const tx = options.find(isTx);
  if (tx) transaction(out, tx, now);
}
