# Kestrel

Check a crypto link, token, contract or wallet signing request before you sign. Find paid crypto
work, research airdrops, practise trading with paper money, and keep an AUD tax log.

Kestrel runs on your own computer. Paste a link, an address, a
contract's source code or what your wallet is asking you to sign, and it tells you in plain English whether it shows signs of a scam, what
it found, where that came from, and which checks couldn't run.

It never asks for a seed phrase or private key. Anything that does is a scam.

## What it checks

| You paste | Kestrel checks |
| --- | --- |
| A link | Lookalike domains (including swapped letters and look-alike Unicode characters), airdrop and claim bait words, wallet pages on free hosting, link shorteners, raw IP addresses, domains registered in the last 60 days, a small trained model that spots addresses written like known scams, the [ScamSniffer](https://github.com/scamsniffer/scam-database) and [MetaMask](https://github.com/MetaMask/eth-phishing-detect) phishing lists, and the GoPlus phishing-site database |
| A signing request | What a signature or transaction would do, read on your computer: unlimited or never-ending approvals, permits, NFTs offered for nothing, fake claims that send your coins away, wallet takeovers, and sign-in messages for the wrong site. The addresses that would gain something are then checked with GoPlus |
| A token or contract address | Honeypots, sell taxes, owner powers (minting, pausing, blacklisting, changing balances), fake copies of real tokens, airdrop-scam tokens, and addresses tied to theft. With an Etherscan key, it also scans the verified source |
| A Solana token | Freeze and mint powers, transfer fees and hooks, and how much a few wallets hold |
| Contract source code | Fake claim functions that pull your tokens or ETH, `setApprovalForAll` in claims, signature permits, `tx.origin` checks, `delegatecall`, self-destruct, upgradeability, owner-controlled fees and blocklists |
| Your wallet address (Approvals tab) | Every token approval you've granted, riskiest first, with a link to revoke them |

**Don't sign** always comes from fixed rules and scam databases, never from an AI's
opinion. The trained model runs on your computer, reads only the address, and can only
add a caution. Any caution finding means **Read before signing**, and if no check could
run the answer is **Couldn't check**, never a false all-clear.

### How the link model was trained

It learned from 330,874 scam addresses listed before August 2026 and 280,789 real ones,
then was tested on addresses it had never seen. The lists are used for training but aren't
included in Kestrel. These figures leave out the scam lists and GoPlus, which run as well.

| Any warning on | Fixed rules | Rules and model |
| --- | --- | --- |
| 10,803 scam addresses first listed from October 2026 | 45.2% | 63.3% |
| 2,579 real crypto sites | 1.5% | 2.1% |
| 20,000 other real sites | 0.3% | 0.6% |

`pip install -e ".[train]"` and `python tools/train_link_model.py` repeat this with
today's lists, so the figures will move a little.

## Paper Desk

Practise trading with paper money against live public prices from an exchange you
choose (BTC Markets by default). It is simulated: Kestrel never asks for exchange API
keys, so it can't trade, move or withdraw anything.

- Market orders walk the exchange's real order book, so fills include slippage,
  partial fills, the venue's fees, lot sizes and minimum order values.
- A fixed-rule risk engine checks every order. Every buy needs a stop, and its size
  is set so a stop-out loses at most 0.5% of the account. One-coin and total exposure
  caps, a daily loss stop and a drawdown stop pause new buys when hit.
- Backtests replay the same strategy and risk code over past candles, filling at the
  next candle's open with spread and market impact.
- Live trading is not part of Kestrel. Software that places real trades can need an
  Australian financial services licence, so it waits on a lawyer's review.

```bash
kestrel paper backtest --strategy sma_cross --symbol BTC/AUD --days 90
kestrel paper start --cash 10000
kestrel paper buy BTC/AUD --stop 95000      # sized from the stop
kestrel paper status
kestrel paper run                           # check stops, limit orders and bots every minute
```

## Ledger

A record of crypto you earn, receive, buy and sell, valued in Australian dollars, with
the details the ATO asks you to keep. Export every entry as CSV with
`kestrel ledger export --out ledger.csv`. Kestrel Pro adds a tax summary per financial
year: income, capital gains (first in, first out, with the 12-month discount) and
losses carried forward. These are estimates for your records, not tax advice.

## Kestrel Pro

Pro adds the breakout and buy-the-dip paper strategies, up to five paper bots, and the
ATO-ready tax summary. Licence keys are checked on your computer; nothing is sent
anywhere. Activate one in Setup or with `kestrel pro activate`.

## Install

**Check a link without installing anything:** the website's link checker runs in your
browser (`docs/check/`, published to GitHub Pages).

**Desktop app:** download the installer for Windows, Mac (Apple silicon) or Linux from
[Releases](https://github.com/monkee123-dash/kestrel/releases/latest). It opens in its own
window and needs nothing else installed. The builds aren't code-signed yet, so the first
time you open one: on Windows choose "More info", then "Run anyway"; on a Mac open it once,
then go to System Settings, Privacy & Security, and choose "Open Anyway".

**With Python 3.11 or newer:**

```bash
pipx install git+https://github.com/monkee123-dash/kestrel
kestrel serve                      # opens the app in your browser
kestrel doctor                     # checks every data source answers from your computer
```

To open it in its own window with `kestrel app`, install the desktop extra:

```bash
pipx install "kestrel-shield[desktop] @ git+https://github.com/monkee123-dash/kestrel"
```

Kestrel isn't on PyPI yet, so `pip install kestrel-shield` won't work.

## Use it from the terminal

```bash
kestrel check uniswap-airdrop-claim.com
kestrel check 0x6B175474E89094C44Da98b954EedeAC495271d0F --chain 1
kestrel check ./SomeContract.sol
kestrel check ./request.json          # a signing request saved to a file
pbpaste | kestrel check -             # or piped in (macOS)
kestrel approvals 0xYourPublicAddress --chain 8453
```

`kestrel check` exits with 2 for danger, 1 for caution and 0 otherwise, so you can use
it in scripts.

## Use it from Claude

Kestrel includes an MCP server with read-only tools: `shield_check`,
`shield_approvals`, `shield_supported_chains`, `bounties_find`, `airdrops_scout`,
`paper_status`, `paper_backtest` and `ledger_summary`. They can look things up and
explain them; they can't sign, send, approve or trade anything.

**Claude Code:** install this folder as a plugin, or add the server directly:

```bash
pipx install "kestrel-shield[mcp] @ git+https://github.com/monkee123-dash/kestrel"
claude mcp add kestrel -- kestrel mcp
```

**Claude Desktop:** add this to your `claude_desktop_config.json`:

```json
{ "mcpServers": { "kestrel": { "command": "kestrel", "args": ["mcp"] } } }
```

## Optional API keys

Kestrel works without keys. Free keys switch on extra checks. Add them in Setup, or from
the terminal:

- **Etherscan** (verified source scanning): get one at <https://etherscan.io/myapikey>, then `kestrel keys set etherscan`.
- **GoPlus** (higher rate limits): `kestrel keys set goplus`.

Keys are stored in your operating system's keychain, never in a file, and only sent to
the service they belong to. You can also set `KESTREL_ETHERSCAN_KEY` or
`KESTREL_GOPLUS_KEY` as environment variables.

## Supported chains

Ethereum, BNB Chain, Polygon, Arbitrum One, Optimism, Base, zkSync Era, Linea, Scroll
and Avalanche C-Chain, plus Solana for token checks.

## Limits

No tool catches every scam. Kestrel's source scan is pattern-based, not an audit, and
the databases it uses only know about scams someone has already reported. A clean
result means none of the checks raised a flag, not that something is safe.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,mcp]"
pytest                    # includes the known-scam test set in tests/scam_set.py
ruff check src tests && mypy

cd ui && npm install && npm run dev   # interface with hot reload, proxied to kestrel serve
npm run build                         # writes the built interface into src/kestrel/web
```

Pro licence keys are Ed25519-signed and checked offline. Before the first release, the
seller runs `python tools/licence_tool.py keygen --out <private path> --install` on their
own computer, which writes the public key into `PUBLIC_KEYS` in
`src/kestrel/pro/licence.py`, and issues keys with `tools/licence_tool.py issue`. The
signing key never goes in this repository. The release workflow refuses to publish
while `PUBLIC_KEYS` is empty.

The website is `docs/`: the landing page and an in-browser link checker
(`docs/check/checker.js`), published by the Website workflow. The checker is a port of
`src/kestrel/shield/url_check.py` and `signing.py`; its rule tables are generated with
`python tools/export_web_rules.py`, and `node --test tests/web/parity.test.mjs` checks
it gives the same findings as the app for every test link. Launch drafts are in `launch/`.

The desktop app is built with PyInstaller from `packaging/kestrel.spec`. The Desktop app
workflow builds Windows, macOS and Linux, starts each build with `--self-check`, and
attaches installers to the GitHub release when a version tag is pushed.

## Licence

Apache 2.0. See [LICENSE](LICENSE). The ScamSniffer and MetaMask lists are downloaded at
runtime from their own repositories and are not bundled.
