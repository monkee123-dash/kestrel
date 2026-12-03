# Security

## What leaves your computer

Kestrel runs locally. The only network requests it makes are lookups for the features you use:

| Request | Sent to | What's sent |
| --- | --- | --- |
| Link checks | GoPlus (`api.gopluslabs.io`) | The link you pasted |
| Scam domain list | GitHub (`raw.githubusercontent.com`) | Nothing about you; the list is downloaded once a day |
| Token and address checks | GoPlus | The address and chain id |
| Approvals | GoPlus | The public wallet address and chain id |
| Source scan (optional) | Etherscan (`api.etherscan.io`) | The contract address and your Etherscan key |
| Bounties | Superteam Earn (`superteam.fun`), GitHub (`api.github.com`) | Fixed searches for open listings, plus your Superteam or GitHub key if you set one. Your skills are matched on your computer |
| Airdrop research | DefiLlama (`api.llama.fi`) | Nothing about you; the public protocol list |
| Paper Desk prices | The exchange you pick (BTC Markets by default) | The trading pair. No exchange API key is used or asked for |
| Ledger AUD price look-up | BTC Markets, then Kraken | The coin and the day |

Pasted source code is scanned on your machine and never uploaded. Check history is kept
in a local SQLite file in your user data folder. There is no Kestrel server, account or
analytics.

## The website's link checker

The checker on Kestrel's website runs in your browser. It downloads ScamSniffer's list
from GitHub and sends the link you paste to GoPlus, the same as the app. Nothing goes to
a Kestrel server, because there isn't one. The site is hosted on GitHub Pages, so GitHub
sees visits the way any web host does. It has no analytics or cookies.

## What Kestrel never does

- Ask for, read or store a seed phrase or private key.
- Sign, send or approve transactions. The MCP tools are read-only for the same reason.
- Listen on anything but `127.0.0.1`. The local API also rejects requests whose Host
  header isn't `127.0.0.1` or `localhost`, which blocks DNS-rebinding attacks from web
  pages.

## Reporting a vulnerability

Please report security issues privately through GitHub's "Report a vulnerability"
button on this repository rather than in a public issue. Include steps to reproduce.
