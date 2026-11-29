# Privy migration — setup only

Owner selected Privy on 29 November 2026. Live trading stays disabled.
Pump-only calls, $2 entries, $30 gross buys / 15 entries per IST day,
and a +10% price sell target remain the authorized requirements.

## Current state

- Owner logged in at https://dashboard.privy.io/. App credentials authenticated
  by a live read-only wallet query on 29 November 2026. App has zero wallets.
- Read-only `check.py` checks a configured wallet's public metadata against
  the exact Pump wallet ending noHL. It cannot import, sign, export, buy or sell.
- No Privy wallet import, delegated signer or trade executor has been enabled.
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
A suitable owner-only encrypted import surface must be verified before import.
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
