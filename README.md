# Kestrel

Check a crypto link, token or contract before you sign anything.

Kestrel runs on your own computer. Paste a link, a `0x` address or a contract's
source code, and it tells you in plain English whether it shows signs of a scam, what
it found, where that came from, and which checks couldn't run.

It never asks for a seed phrase or private key. Anything that does is a scam.

## What it checks

| You paste | Kestrel checks |
| --- | --- |
| A link | Lookalike domains (including swapped letters and look-alike Unicode characters), airdrop and claim bait words, link shorteners, raw IP addresses, the [ScamSniffer](https://github.com/scamsniffer/scam-database) phishing list, and the GoPlus phishing-site database |
| A token or contract address | Honeypots, sell taxes, owner powers (minting, pausing, blacklisting, changing balances), fake copies of real tokens, airdrop-scam tokens, and addresses tied to theft. With an Etherscan key, it also scans the verified source |
| Contract source code | Fake claim functions that pull your tokens or ETH, `setApprovalForAll` in claims, signature permits, `tx.origin` checks, `delegatecall`, self-destruct, upgradeability, owner-controlled fees and blocklists |
| Your wallet address (Approvals tab) | Every token approval you've granted, riskiest first, with a link to revoke them |

The verdict comes from fixed rules, not an AI's opinion: any danger finding means
**Don't sign**, any caution finding means **Read before signing**, and if no check could
run the answer is **Couldn't check**, never a false all-clear.

## Install

You need Python 3.11 or newer.

```bash
pipx install kestrel-shield        # or: pip install kestrel-shield
kestrel serve                      # opens the app in your browser
```

Until it's published on PyPI, install from the source folder instead:

```bash
pipx install /path/to/kestrel
```

## Use it from the terminal

```bash
kestrel check uniswap-airdrop-claim.com
kestrel check 0x6B175474E89094C44Da98b954EedeAC495271d0F --chain 1
kestrel check ./SomeContract.sol
kestrel approvals 0xYourPublicAddress --chain 8453
```

`kestrel check` exits with 2 for danger, 1 for caution and 0 otherwise, so you can use
it in scripts.

## Use it from Claude

Kestrel includes an MCP server with three read-only tools: `shield_check`,
`shield_approvals` and `shield_supported_chains`. They can look things up and explain
them; they can't sign, send or approve anything.

**Claude Code:** install this folder as a plugin, or add the server directly:

```bash
pipx install "kestrel-shield[mcp]"
claude mcp add kestrel -- kestrel mcp
```

**Claude Desktop:** add this to your `claude_desktop_config.json`:

```json
{ "mcpServers": { "kestrel": { "command": "kestrel", "args": ["mcp"] } } }
```

## Optional API keys

Kestrel works without keys. Free keys switch on extra checks:

- **Etherscan** (verified source scanning): get one at <https://etherscan.io/myapikey>, then `kestrel keys set etherscan`.
- **GoPlus** (higher rate limits): `kestrel keys set goplus`.

Keys are stored in your operating system's keychain, never in a file, and only sent to
the service they belong to. You can also set `KESTREL_ETHERSCAN_KEY` or
`KESTREL_GOPLUS_KEY` as environment variables.

## Supported chains

Ethereum, BNB Chain, Polygon, Arbitrum One, Optimism, Base, zkSync Era, Linea, Scroll
and Avalanche C-Chain.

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

## Licence

Apache 2.0. See [LICENSE](LICENSE). The ScamSniffer list is downloaded at runtime from
its own repository and is not bundled.
