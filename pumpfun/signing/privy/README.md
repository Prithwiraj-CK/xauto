# Privy migration — setup only

Owner selected Privy on 29 November 2026. Live trading stays disabled.
Pump-only calls, $2 entries, $30 gross buys / 15 entries per IST day,
and a +10% price sell target remain the authorized requirements.

## Current state

- Owner logged in at https://dashboard.privy.io/. App credentials authenticated
  by a live read-only wallet query on 29 November 2026. App has zero wallets.
- Read-only `check.py` checks a configured wallet's public metadata against
  the exact Pump wallet ending noHL. It cannot import, sign, export, buy or sell.
- Browser-encrypted import helper is implemented. A real HPKE channel and
  deny-all setup policy were verified through Privy on 29 November 2026.
  Owner completed import at 09:02 UTC on 29 November 2026. Independent wallet
  and policy API reads verified the matching Pump address, one deny-all policy,
  and zero delegated signers. No delegated signer or
  trade executor has been enabled.
- Existing Turnkey import-only restrictions remain in place; no paid plan chosen.

## Credentials

Use `~/.config/sinclair-call-desk/privy.env`, owned by the current user,
permissions 0600, outside this repository. Fields:

```dotenv
PRIVY_APP_ID=PASTE_APP_ID
PRIVY_APP_SECRET=PASTE_APP_SECRET
PRIVY_WALLET_ID=PASTE_WALLET_ID_AFTER_IMPORT
```

These are app credentials and public wallet metadata, never a wallet private key
or seed. Do not paste secrets into chat. Do not log API responses or exceptions.
Run `python3 pumpfun/signing/privy/check.py` after configuration. With a blank
wallet ID it looks up the exact Pump address; an empty result reports
`awaiting_wallet_import`, never execution readiness.
Its sanitized report is under ignored `pumpfun/data/privy-status.json`.

## Import and permissions remain gated

Privy documents an HPKE init/encrypt/submit import route. Plaintext wallet keys
must never pass through our backend, files, logs or agent tools. The documented
Node import method accepts a plaintext key and is therefore excluded here.
The owner approved the local browser-encrypted import page on 29 November 2026.
The key-entry frame is isolated on loopback port 8790; its CSP blocks network
requests. The parent on port 8789 receives only ciphertext via origin-checked
postMessage. The bridge accepts only canonical HPKE ciphertext/encapsulated-key
fields and fixes the destination address and deny-all policy server-side.
The user performs secret entry without agent inspection. Do not create a new
funded address or silently change the linked wallet.

Before delegation, prepare an explicit policy for owner review. Verify actual
policy semantics, swap instruction compatibility, ownership and revocation.
Wallet metadata alone does not prove restricted permissions. No unrestricted
signer, export permission or policy-management permission is authorized.

Before live execution: enforce durable daily budget reservations, deduplication,
uncertain-transaction reconciliation, current $2 sizing, transaction validation,
and sell monitoring. Pump automatic publishing remains unimplemented. Switching
signing providers alone does not complete the automation.

## Sources checked 29 November 2026

- [Pricing](https://www.privy.io/pricing): Developer 0–499 MAU, 50K free
  signatures and $1M monthly transaction volume. At 15 completed round trips
  per day for 30 days, 900 signatures fit the published quota. This excludes
  chain fees, swap fees, slippage and any extra signing operations.
- [Private-key import](https://docs.privy.io/wallets/wallets/import-a-wallet/private-key)
- [Encrypted import architecture](https://docs.privy.io/wallets/wallets/import-a-wallet/architecture)
- [Delegation](https://docs.privy.io/controls/common-use-cases/delegation)
- [Solana policy examples and ALT limits](https://docs.privy.io/controls/policies/example-policies/solana)
- [Wallet metadata endpoint](https://docs.privy.io/api-reference/wallets/get)

## Running the encrypted import helper

From this directory run `npm ci --ignore-scripts`, then `node import-server.mjs`.
Open http://127.0.0.1:8789/. The owner enters the 64-byte base58 Solana key
inside the isolated field, clicks **Encrypt in this browser**, then
**Import encrypted wallet**. Never inspect the filled frame, screenshots,
clipboard or browser storage. Check only the public receipt and Privy metadata
after owner completion. This is a custom local UI, not a Privy-hosted key-entry
form. Browser memory and installed extensions remain part of the trust boundary.

Preparing creates a deny-all Solana policy and requests a temporary HPKE public
key. The policy is re-read before submission; imported wallet metadata is
independently fetched after submission. The app secret retains configuration
authority; a separate owner/delegated control model is not configured yet.

Receipt: `~/.config/sinclair-call-desk/privy-import-status.json` (public metadata
only). A previous attempt blocks startup retries pending inspection. Uncertain
submissions are never automatically retried. Channels expire after 10 minutes.
No wallet ID is written into the credentials file automatically.

Validation: 5 Node tests cover HPKE round-trip with a synthetic key, wrong-wallet
rejection, ciphertext payload shape, cross-origin/CSRF rejection, and strict
deny-policy matching. Six Python account-check tests also pass. Local routes
and the blank browser page were checked. The owner's real import was completed and independently verified on
29 November 2026; signing and execution remain disabled.
