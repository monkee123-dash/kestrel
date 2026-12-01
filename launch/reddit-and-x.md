# Reddit and X

Share what you learn building Kestrel, and link it rarely. A common rule of thumb is
nine helpful posts or comments for every one about your own project. Many crypto
subreddits remove self-promotion outright, so read each sub's rules and pinned posts
first, and ask the mods when unsure.

## Where it fits

| Place | Fit | Notes |
| --- | --- | --- |
| r/SideProject | Good | Self-promotion is the point. Explain what you built and what you learned |
| r/opensource | Fair | Lead with the code and the licence, not the product |
| r/ethdev | Fair, for the contract scanner | Ask for false positives and negatives. Technical tone |
| r/Python | Fair, for the build story | Only if the post is about the engineering (FastAPI, local-only design) |
| r/CryptoCurrency | Comments only | Hostile to anything that looks like shilling. Help with scam questions; don't link unless asked |
| r/AusFinance, r/fiaustralia | Comments only | Help with ATO crypto questions; link the ledger only if someone asks for a tool |

## Reddit drafts

**r/SideProject**

> **I built a local app that checks crypto links for scam signs before you connect a wallet**
>
> [Why you built it, in your own words.]
>
> What it does: paste a link, a token address or a contract, and it explains in plain
> English what looks wrong, with the source for each finding. It runs on your
> computer, never asks for keys, and says "Couldn't check" rather than giving a false
> all-clear when it's offline.
>
> Things I learned:
> - Lookalike domains are mostly swapped or doubled letters and Unicode look-alikes;
>   a small confusables table catches a lot.
> - Fixed rules were easier to trust than a model's opinion. People want to know *why*.
> - Simulated trading looks great until you add fees and slippage. I made the paper
>   desk fill against the real order book for that reason.
>
> Open source (Apache 2.0): https://github.com/monkee123-dash/kestrel
> I'd really like examples of scam links it misses.

**r/ethdev**

> **Pattern rules for spotting fake "claim" contracts: what am I missing?**
>
> I've been writing rules that flag drainer-style contracts from source: claim
> functions that call transferFrom on the caller's tokens, setApprovalForAll inside a
> claim path, permit-based pulls, tx.origin checks, delegatecall to a settable
> address, owner-settable fees and blocklists.
>
> They live in an open-source tool (link below), but the question is about the rules:
> which patterns have you seen in the wild that these would miss, and which would
> cause false positives on legit contracts?
>
> https://github.com/monkee123-dash/kestrel/tree/main/src/kestrel/shield

## X / Twitter build-in-public

Short, specific, one idea each. Link at most one post in ten.

1. > Spent today on lookalike domains. The most common trick isn't Unicode, it's just
   > two swapped letters. "uinswap", "metamsak". Easy to miss on a phone.
2. > A backtest that ignores fees is a story, not a test. Added spread and order-book
   > slippage to my paper trading sim and watched a "great" strategy go flat.
3. > Design rule for a scam checker: if no check could run, never say "looks fine".
   > Say "couldn't check". Silence isn't safety.
4. > Every buy in the paper desk needs a stop, and size comes from the stop, not from
   > how confident you feel. Half a percent of the account per trade, max.
5. > Reminder: nobody legitimate will ever ask for your seed phrase. Not support, not
   > an airdrop, not a "wallet sync". Not even the tool I'm building.
6. > ATO wants the AUD value of crypto on the day you received it. Built a little
   > ledger that looks up the day's close for you. Records, not tax advice.
7. > Kestrel 0.3.0 is out: local scam checks, a paper trading desk with real fees, and
   > an AUD tax log. Free, open source, never asks for keys.
   > https://github.com/monkee123-dash/kestrel
