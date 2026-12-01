# Trust checklist

Crypto users have been burnt by "safety tools" that turned out to be drainers. Every
item here is something a careful person will look for before installing.

## Before launch

- [ ] Repo is public, with the README, CHANGELOG, SECURITY.md and licence visible.
- [ ] Released on PyPI as `kestrel-shield` from the GitHub release workflow (trusted
      publishing, so the package visibly comes from this repo).
- [ ] `PUBLIC_KEYS` set with `python tools/licence_tool.py keygen --out <private path> --install`,
      run on your own computer. The signing key never goes in the repo, a chat or a
      shared folder.
- [ ] Checkout through a merchant of record (Paddle or Creem) that handles GST and
      refunds. Run `python tools/licence_tool.py set-buy-url https://...` with the
      checkout link.
- [ ] Refund policy published (draft in [policies.md](policies.md)).
- [ ] `kestrel doctor` passes on a clean computer, ideally Windows and macOS.
- [ ] Landing page live, with real screenshots and no stock images.
- [ ] A support email that you actually read, on the landing page and in SECURITY.md.

## Things the app already does

- Never asks for a seed phrase, private key or exchange API key, and says so on
  every screen.
- Rejects a seed phrase or private key typed into the ledger's wallet field.
- Shows "Couldn't check" rather than an all-clear when no check ran.
- Names the source of every finding.
- Labels the Paper Desk "Simulated" and requires reading a risk notice first.
- Says "estimates, not tax advice" on every tax figure.
- Pro licences are checked offline. No telemetry.

## Being visible

- [ ] Your name or a consistent handle on the GitHub org, landing page and posts.
      People trust a person more than a logo.
- [ ] A short "why I built this" in the first Discord post and the Show HN text.
- [ ] Screen recordings of the real app, not mock-ups.
- [ ] Answer bug reports in public, and link the fix in the changelog.
