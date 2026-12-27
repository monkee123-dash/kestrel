# Show HN and Product Hunt

## Show HN

Show HN posts have to be something people can try now, with no sign-up or email
wall. The title is neutral and plain: no "best", no exclamation marks. Don't ask
anyone to upvote, and write every reply yourself.

**Title**

> Show HN: Kestrel, a local app that checks crypto links for scam signs

**URL:** https://github.com/monkee123-dash/kestrel

**Text**

> Kestrel is a small open-source Python app that runs on your own machine. You paste
> a link, a token address or a contract's source, and it tells you in plain English
> whether it shows signs of a scam, what it found, and where each finding came from.
>
> [One or two sentences on why you built it, in your own words.]
>
> Some design choices people may want to argue with:
>
> - "Don't sign" comes from fixed rules and scam databases. A small model that runs
>   locally can add a caution to a link, never a "Don't sign". If no check could run (offline, rate-limited), it says "Couldn't check"
>   rather than showing an all-clear.
> - Lookalike detection handles swapped letters and confusable Unicode, and checks
>   against ScamSniffer's open list and GoPlus.
> - Pasted Solidity is scanned locally with pattern rules for fake claim functions,
>   setApprovalForAll in claims, permit signatures, tx.origin, delegatecall and so on.
>   It's heuristic and I'd love examples it gets wrong.
> - It binds to 127.0.0.1 and rejects other Host headers to block DNS rebinding.
>
> It's grown a couple of extras: a paper-trading desk that fills against the real
> order book (with fees, slippage and a risk engine that requires a stop), and an AUD
> tax ledger for Australians. Neither touches real money or keys.
>
> `pipx install git+https://github.com/monkee123-dash/kestrel && kestrel serve`, or `kestrel check <link>` in a
> terminal. Apache 2.0. Feedback very welcome, especially false negatives.

**Likely questions, and honest answers to have ready**

- *Why not a browser extension?* Extensions see every page you visit. A local app
  only sees what you paste. An extension might come later.
- *Isn't GoPlus a third party?* Yes. The link or address you check is sent to it, and
  SECURITY.md lists every request. Pasted source code never leaves your machine.
- *How do you make money?* An optional Pro licence for extra paper strategies and the
  tax summary. The safety checks are free.
- *What does it miss?* Anything new enough not to be on a list and not lookalike-
  shaped. It says what it checked; it isn't a guarantee.

## Product Hunt

Treat Product Hunt as a way to be seen, not a sales channel. Show what the free
version does before any mention of Pro.

**Name:** Kestrel
**Tagline (60 characters max):** Check crypto links for scam signs before you sign
**Topics:** Crypto, Privacy, Open Source, Developer Tools

**Description (260 characters max)**

> Paste a crypto link, token or contract and Kestrel tells you in plain English whether
> it looks like a scam, and why. Runs on your computer, never asks for keys, free and
> open source. Also: paper trading with real fees, and an AUD tax log.

**Gallery (in order)**

1. Check screen with a "Don't sign" verdict (`docs/img/share.png`).
2. The same in dark mode.
3. Approvals list.
4. Paper Desk, with "Simulated" visible.
5. Ledger.
6. A 30-second screen recording (short video 1).

**Maker's first comment**

> Hi, I'm [name]. [Why you built it, two sentences.]
>
> Kestrel is free for every safety check. It runs locally, so there's no account and
> nothing to sign up for. Pro (A$19 a month) adds more paper-trading strategies and
> an Australian tax summary, for people who want to support it.
>
> The thing I most want to hear: a scam link Kestrel didn't flag. Those turn into new
> rules.

**Launch day:** 12:01 AM Pacific is when the day starts (about 7 PM in Sydney in
summer). Tell your own followers and Discord that it's live; don't ask for upvotes.
