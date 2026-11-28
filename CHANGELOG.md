# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## 0.1.0 (unreleased)

First release of Kestrel Shield.

- Link checks: lookalike domains (homoglyphs, swapped letters, Cyrillic and Greek look-alikes, punycode), bait words, shorteners, IP hosts, ScamSniffer blacklist, GoPlus phishing sites.
- Token and address checks via GoPlus: honeypots, taxes, owner powers, fake tokens, airdrop-scam tokens, addresses tied to theft.
- Pattern scan of Solidity source for fake-claim drainers and rug-pull controls, with line numbers.
- Wallet approvals list ranked by risk, with a Revoke.cash link.
- Local web app (`kestrel serve`), terminal commands, and a read-only MCP server.
- Known-scam test set: every scam is flagged and no legitimate site gets a danger verdict.
