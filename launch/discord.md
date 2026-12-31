# Discord

Kestrel's own server is where people ask for help, report bugs and suggest features.
Grow it from your own posts and the landing page. Discord's rules ban unsolicited bulk
DMs, self-bots (automating a user account) and inflating member counts, so none of
that, ever.

## Server setup

**Name:** Kestrel
**Icon:** the Kestrel mark from `docs/favicon.svg`, exported at 512 px.

**Channels**

| Channel | Purpose | Who can post |
| --- | --- | --- |
| #welcome | Rules and the seed-phrase warning (below) | Mods only |
| #announcements | Releases, one post per release | Mods only |
| #start-here | Install steps and `kestrel doctor` | Mods only |
| #help | Install problems and questions | Everyone |
| #was-this-a-scam | Paste a link Kestrel flagged (or missed) and talk it through | Everyone |
| #paper-desk | Strategies, backtests, risk settings. Simulated only | Everyone |
| #tax-ledger | Australian crypto tax record-keeping questions | Everyone |
| #bugs | Bug reports, with `kestrel --version` and what you did | Everyone |
| #ideas | Feature requests | Everyone |

**Settings**

- Verification level: Medium (verified email, account older than 5 minutes).
- Explicit content filter: on for all members.
- Turn on AutoMod's spam and mention-spam rules. Add a keyword rule that blocks and
  alerts on: `seed phrase`, `recovery phrase`, `private key`, `validate your wallet`,
  `wallet sync`, `dapp rectify`, `support ticket`, `airdrop claim`.
- Turn off "Allow direct messages from server members" in the server's privacy
  defaults, and say so in #welcome. Scammers DM people who post in #help.
- No bots that need admin permissions. If you add a moderation bot, give it only the
  permissions it needs.

**Roles:** Founder, Mod, Pro (opt-in, for people who want to show support; never
gated content you promised was free).

## #welcome

> Welcome to Kestrel's server. Kestrel is a free, open-source app that checks crypto
> links, tokens and contracts for scam signs before you sign.
>
> **Nobody from Kestrel will ever DM you first.** Nobody here will ever ask for your
> seed phrase, private key or an exchange API key. Anyone who does is a scammer, even
> if their name looks like a mod's. Report them and block them.
>
> Rules:
> 1. Be kind. Everyone was new once.
> 2. No shilling coins, projects, referral links or signal groups.
> 3. No financial advice, given or asked. The Paper Desk is practice with fake money.
> 4. Don't post screenshots that show your wallet's private details or balances you
>    want kept private.
> 5. Bug reports in #bugs, questions in #help.
>
> Install: https://github.com/monkee123-dash/kestrel

## #announcements, first post

> Kestrel 0.3.0 is out.
>
> [One or two sentences on why you built it, in your own words.] It runs on your
> computer, never asks for keys, and tells you in plain English what looks wrong with
> a link before you connect a wallet.
>
> New in 0.3.0:
> - **Paper Desk:** practise trading with paper money against live BTC Markets prices,
>   with real fees and slippage and a risk engine that makes you set a stop.
> - **Ledger:** keep an AUD record of crypto you earn and sell, and export it for your
>   tax agent.
> - `kestrel doctor` checks every data source works from your computer.
>
> Install with `pipx install git+https://github.com/monkee123-dash/kestrel`, then `kestrel serve`.
> Full changelog: https://github.com/monkee123-dash/kestrel/blob/main/CHANGELOG.md
>
> If something breaks, #bugs. If Kestrel missed a scam, #was-this-a-scam, so I can add
> a rule for it.

## Getting people in, within the rules

- Link the server from the landing page and the README.
- Mention it at the end of your own posts and videos.
- List it on server directories that allow software communities (read each one's
  rules first).
- In other servers, only post in a #self-promo or #showcase channel where the rules
  say that's allowed, once. Otherwise just help people, and let your profile link do
  the work.
- An AMA in a bigger server is fine if their admins invite you or agree first.
