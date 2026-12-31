# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## 0.4.0 (unreleased)

Kestrel reads what your wallet is asking you to sign.

- Signing requests: paste the typed data, transaction, call data or sign-in message from your wallet. Kestrel explains what it would do and warns about unlimited or never-ending approvals, permits, NFTs offered for nothing, fake claims, wallet takeovers and sign-ins for the wrong site. The request is read on your computer, and the addresses that would gain something are checked with GoPlus. In the app, the website, the terminal and the MCP server.
- A small model, trained on hundreds of thousands of reported scam addresses, that spots links written like known scams. It runs on your computer and in the browser on the website, reads only the address, and can only add a caution. With it, Kestrel's own link checks warn about 63% of scam addresses first listed since October, up from 45%.
- Solana tokens: freeze and mint powers, transfer fees and hooks, and how much a few wallets hold.
- Links: MetaMask's phishing list, a warning for domains registered in the last 60 days, about 38 more brands, and wallet pages on free hosting. Names that only contain a brand ("berachain", "chainlink") are no longer called fakes.
- A link that only Kestrel's own rules could check now says "Couldn't check" instead of "No warnings found".
- Recovery phrases and private keys pasted by mistake are refused before anything is looked up or saved.
- A home screen that starts with the checker, clearer navigation, and "What to do now" steps on every "Don't sign".
- Add or remove API keys in Setup, without a terminal.
- Bounties: reposted listings, giveaway spam and implausible rewards are left out.
- Website: signing requests in the checker, and link previews when the site is shared.
- Fixed install instructions: Kestrel isn't on PyPI yet, so they now install from GitHub.

## 0.3.0 (2026-12-04)

Paper trading, a tax log for Australians, and Kestrel Pro.

- Paper Desk: practise trading with paper money against live public prices. Market orders walk the real order book, so fills include slippage, partial fills and the venue's fees, lot sizes and minimums. Limit orders rest until the price trades through them.
- Risk engine: fixed rules, not an AI, approve every order. Every buy needs a stop, and its size is set so a stop-out loses at most 0.5% of the account (adjustable up to 1%). Caps on one coin and on total exposure, a daily loss stop and a drawdown stop. Spot only: no shorting, borrowing or leverage.
- Strategies and bots: trend follow (free), breakout and buy-the-dip (Pro). A bot acts once per closed candle through the same risk engine.
- Backtester: replays the same strategy and risk code on past candles, filling at the next open with spread and market impact. Shows the return next to just holding, worst drop, fees and a typical 30-day range.
- Live trading stays locked. The Paper Desk shows the conditions it would need, including a legal review of Australian licensing.
- Ledger: record crypto income, airdrops, buys, sells and swaps with the details the ATO asks for. AUD price look-up from Australian exchanges. Free CSV export of every entry.
- Tax summary (Pro): each financial year's income and capital gains, first in first out, with the 12-month discount and losses carried forward, plus a CSV for your tax agent.
- "Got paid? Log it in the ledger" on bounties and "Received an airdrop? Log it" on the watchlist.
- Kestrel Pro: licence keys checked offline on your computer. Pro adds the extra strategies, up to five bots and the tax summary.
- CLI: `kestrel paper`, `kestrel ledger`, `kestrel pro`. MCP (read-only): `paper_status`, `paper_backtest`, `ledger_summary`.
- Desktop app: installers for Windows, macOS and Linux that open Kestrel in its own window, with nothing else to install. `kestrel app` does the same from a Python install.
- Website: a landing page and a link checker that runs in the browser, with the same rules as the app. It can be installed as an app from the browser.
- Lookalike links with hyphens or underscores ("meta-mask.io", "uni_swap.org") are now caught, and ordinary words near a brand name ("finance.yahoo.com") no longer count as imitating it.
- The local API refuses changes requested by other websites, so a page open in the same browser can't add ledger entries, place paper orders or change settings.
- `kestrel doctor` checks that every live data source answers from your computer, each with its own time limit, and says which ones are blocked.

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
