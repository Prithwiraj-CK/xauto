# Privy signing and owner setup

Owner selected Privy on 29 November 2026. Live trading stays disabled.
Pump-only calls, $2 entries, $30 gross buys / 15 entries per IST day,
and a +10% price sell target remain the authorized requirements.

## Current state

- Owner logged in at https://dashboard.privy.io/. App credentials authenticated
  by live read-only wallet queries on 29 November 2026. The active repaired app
  contains the matching imported Pump wallet with verified ownership.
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
and sell monitoring. A browser publisher is implemented and fixture-tested;
actual Pump submission remains unverified. Switching signing providers alone
does not complete live verification.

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

Preparing verifies the registered owner quorum in the selected app, creates an
owner-controlled deny-all Solana policy, and requests a temporary HPKE public
key. The initial encrypted submission must include that owner. The policy is
re-read before submission and returned wallet ownership is independently verified.
Delegated signing and trading remain disabled. Never import ownerless and assume
ownership can be added later.

For a separately staged repair app, run
`SINCLAIR_PRIVY_SETUP_PROFILE=privy-repair node import-server.mjs`. Credentials,
public owner registration, and receipt then use the `privy-repair` subdirectory
of `~/.config/sinclair-call-desk/`. The default app and its receipt are preserved.
The page displays the selected app ID. Registration must belong to this app;
the helper verifies its threshold and sole public key through Privy.

Receipt: `~/.config/sinclair-call-desk/privy-import-status.json` (public metadata
only). A previous attempt blocks startup retries pending inspection. Uncertain
submissions are never automatically retried. Channels expire after 10 minutes.
No wallet ID is written into the credentials file automatically.

Validation: 6 Node tests cover HPKE round-trip with a synthetic key, wrong-wallet
rejection, ciphertext payload shape, cross-origin/CSRF rejection, and strict
deny-policy matching, and rejection of an initial import without an owner. Six Python account-check tests also pass. Local routes
and the blank browser page were checked. The owner's real import was completed and independently verified on
29 November 2026; signing and execution remain disabled.

## Staged execution code, 29 November 2026

The owner requested completing the execution workflow. New modules:

- `route-decoder.mjs`: complete bounded Borsh decoding against the mainnet
  program's own Anchor IDL, including `routeV2`. The IDL account, observed slot
  and SHA-256 provenance are recorded in `jupiter-onchain-idl-source.json`.
- `validate-transaction.mjs`: read-only lookup resolution, instruction checks,
  token-account and mint-extension checks, simulation, output/debit checks and
  owner/close-authority checks for newly funded rent accounts. Only supported
  exact-input Metis routes pass. Freezeable mints and unsupported extensions
  are rejected. This does not guarantee a fill or future rent recovery.
- `orders.mjs`: prepares an order at no more than $2 and requotes if necessary.
  No custom fee/slippage cap is added. Sells quote the tracked quantity only.
- `transport.mjs`: remote Privy signing, signature/message verification, durable
  one-attempt journal, Jupiter submission and chain reconciliation. The owner
  key is never loaded by runtime code. Importing the module performs no I/O.
- `bridge.mjs`: stdin JSON interface. Live requests require a durable budget or
  tracked-position record, explicit owner activation, and configured grants.
- `../../trade_worker.py`: owner-started coordinator, pending signature recovery,
  budget reservations, chain-confirmed positions, +10% target exits, a private
  publication-task queue, and a Discord outbox. Default invocation is read-only.

A fresh unsigned preview passed at $1.999049263824857, resolving three lookup
tables and simulating `routeV2`. No real signing or submit path was run. Tests
cover negative transaction cases, no sends while disabled, uncertain outcomes,
quote sizing, mock-confirmed entry/exit, preservation of pre-existing holdings,
and reconciliation recovery. Provider signing, successful broadcast, a live
buy/sell cycle, publication, and automatic rent cleanup remain unverified.

### Historical ownership blocker — original app

The setup deny-all policy was assigned to the verified Sinclair owner quorum.
A signed no-op policy update returned HTTP 200, confirming that owner's API
authorization works. Assigning that owner to the wallet returned HTTP 403 via
both the documented REST route and official Node SDK. The provider returned
only “This operation is unable to complete”; the precise cause is unestablished.
Dashboard wallet editing also showed Owner, Policy and Add signer disabled.
The wallet remains ownerless, with zero additional signers and deny-all intact.
No broader signing policy was granted and no financial worker was started.
Do not treat another API retry or a flipped enabled flag as a resolution.

Additional ownership comparison after the owner asked to continue: a wallet
PATCH with its existing policy list succeeded (HTTP 200). Owner assignment
using the documented public-key form also returned HTTP 403. This rules out
a completely read-only app secret or a failure of every wallet PATCH. It does
not establish why Privy rejects this ownership change. The wallet was imported
without an owner; do not describe the import as a fully configured signer.
No restricted full-access-secret alternative exists in Privy's documented
access levels: the other access level is read-only and cannot sign. Do not
replace the owner model with an unrestricted wallet API secret.

## Ownerless import repair investigation — 29 November 2026

Two unfunded synthetic comparisons established that importing with an owner
works, while adding an owner after an ownerless import returns HTTP 403. A
second import of the same address in one app returns HTTP 400. Importing the
same synthetic address into a separate app succeeded with its owner assigned
at import time. No user wallet key was handled and no blockchain transaction
was signed or submitted in these tests. The owner completed the encrypted import into the fresh app at 14:40:55 UTC.
Independent reads verified its address, owner, owner-controlled deny-all policy,
and zero delegated signers. An owner-authorized no-op policy-list update also
succeeded. Active local credentials now target this repaired app; prior
credentials and the original receipt were backed up. A bot authorization key
is registered in the new app but has not been delegated to the wallet.
Do not archive, delete, or weaken the original wallet as a workaround.

## Current activation blockers

The owner requested live activation after the repair. Ownership is resolved;
the remaining owner steps are review of the staged restricted policy, wallet
delegation, dedicated publisher login and first real execution/publication verification.
The current worker intentionally refuses to start without publisher readiness.
The documented Pump public API currently offers read scopes, not callout writes.
No provider grant, signed financial transaction, live activation file, or live
worker was created as part of the repair. Final financial activation belongs
to the owner; do not mark the publisher ready to bypass the start check.

## Publisher and owner launcher — 29 November 2026

`publisher-core.mjs` and `pump-publisher.mjs` implement a dedicated-profile
Chrome publisher for owner operation. Only chain-confirmed open-position tasks
are eligible. It checks the logged-in account, holding gate and unique source
link. An own-account permalink plus source content is required for completion.
Lost submissions are uncertain, not automatically retried. A stopped/failed
publisher gates new buys; sell monitoring is independent. Verified receipts
feed the dashboard, prospective paper ledger and Discord outbox.

`policy-candidate.mjs` trims the authoritative IDL and generates the explicit
review candidate. Privy accepted the schema and its returned semantic content
was verified. The candidate was not attached. `policy-compatibility.mjs` blocks
ALT-loaded critical accounts and unsupported route variants before signing.
The provider reorders rules; policy comparison ignores that ordering and
generated IDs while preserving IDL account/type order.

`owner-setup.mjs` offers read-only status, an explicit owner-operated reviewed
grant, and separate owner-operated live activation. The interactive
`Start Pump Trading.command` never supplies GRANT or START itself. Actual
signing, execution, public submission and target exit remain unverified.
Application-only spending and destination constraints are explained in
[the owner setup guide](../../LIVE_SETUP.md). No grant/start mode was run by
the agent.
