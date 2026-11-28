# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## 0.2.0 (unreleased)

Bounties, airdrop research and a weekly digest.

- Bounty radar: open Superteam Earn listings and GitHub bounty issues, ranked by reward per competitor, your skills and time left, with the reason for each rank. New or unstarred GitHub repos get a trust warning, and no sponsor takes more than two places near the top.
- "How to enter" checklists per listing type. You review and submit your own work.
- Airdrop research: protocols with no token yet from DefiLlama, scored on money locked, growth, category and age. Research only, for one wallet.
- Watchlist with notes and a last-used date for protocols you are trying.
- This week: the best bounties, protocols and wallet safety summary on one screen.
- Profile with your skills and public wallet address.
- CLI: `kestrel bounties`, `kestrel airdrops`, `kestrel superteam connect`. MCP: `bounties_find`, `airdrops_scout`.

## 0.1.0 (unreleased)

First release of Kestrel Shield.

- Link checks: lookalike domains (homoglyphs, swapped letters, Cyrillic and Greek look-alikes, punycode), bait words, shorteners, IP hosts, ScamSniffer blacklist, GoPlus phishing sites.
- Token and address checks via GoPlus: honeypots, taxes, owner powers, fake tokens, airdrop-scam tokens, addresses tied to theft.
- Pattern scan of Solidity source for fake-claim drainers and rug-pull controls, with line numbers.
- Wallet approvals list ranked by risk, with a Revoke.cash link.
- Local web app (`kestrel serve`), terminal commands, and a read-only MCP server.
- Known-scam test set: every scam is flagged and no legitimate site gets a danger verdict.
