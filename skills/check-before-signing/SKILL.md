---
name: check-before-signing
description: Use when the user shares a crypto link, token or contract address, Solidity code, or a wallet signing request (typed data, a transaction, call data or a sign-in message) and asks whether it's safe, legit, a scam, or OK to connect a wallet, claim, approve or sign.
---

# Check before signing

1. Run the Kestrel `shield_check` tool on exactly what the user shared. For an address, ask which chain if it isn't clear, then pass its chain id (1 Ethereum, 8453 Base, 42161 Arbitrum, 10 Optimism, 56 BNB Chain, 137 Polygon). For a signing request, pass the whole text the wallet showed.
2. Lead with the verdict in plain words: "Don't sign", "Read before signing", "No warnings found" or "Couldn't check".
3. List each finding's title and one-line meaning, most serious first, and name its source.
4. Say which checks didn't run and why. Never present "Couldn't check" or a partial check as safe.
5. If the user mentions approvals or a drained wallet, run `shield_approvals` on their public address and point them to the revoke link.

Never ask for a seed phrase or private key, and tell the user to treat any site or person asking for one as a scam. A clean result isn't a guarantee; say so.
