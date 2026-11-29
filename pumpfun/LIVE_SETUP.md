# Pump calls and Jupiter trading: owner setup

Open **http://127.0.0.1:8792/**. The local approval page is served by
`com.sinclair.owner-controls`. Starting that page never grants signing access
or activates trading. `Start Pump Trading.command` now opens this page.

## Existing signed-in Chrome session

The dedicated Playwright Google login did not complete. Use the prepared
**Sinclair Pump Connector** with your existing signed-in Pump tab instead.
It does not contact Google, copy cookies, read auth tokens, import wallet keys,
change browser security flags or bypass a sign-in warning.

The owner must install the local extension from
`/Users/prithiraj/sinclair-call-desk/pump-extension`. Browser-control policy
prevents the agent from opening Chrome's extension manager or performing this
installation through another control surface. In Chrome's **Manage Extensions**,
review the local extension and load that directory yourself if you approve it.
No extension installation has been performed by the agent.

Permissions: local extension storage, host access to `https://pump.fun/*` and
`http://127.0.0.1/*`. Chrome's local-address permission covers ports broadly;
this implementation only sends requests to `127.0.0.1:8792`. It has no cookies,
Google, debugger, general scripting or all-sites permission. Its content script
only runs on Pump pages. The source is in `pump-extension/`.

After installation:

1. In the extension popup, click **Connect Pump tab**. This reloads the existing
   Pump profile tab and verifies Sinclair6969 and the wallet ending noHL.
2. On the local approval page, read and accept the policy limitations, then
   click **Grant reviewed signing permission** yourself.
3. Separately accept real-money mode and click **Start real-money trading**.

Do not approve a sign-in security bypass or export session cookies. If Chrome
or an account administrator blocks installation, stop and report the actual
message. The connector has not yet been installed or exercised in a live post.

The implementation is staged. It has not completed a real automated buy, Pump
publication and target sell. The agent has not granted the bot wallet access or
started live trading. The repaired wallet and its owner are verified.

## What the grant means

The proposed policy is schema-accepted by Privy and its returned content matches
the review artifact. This does **not** verify actual policy evaluation or signing.
The agent left it unattached. The owner-started setup command is the grant step.
Review files are outside git under `~/.config/sinclair-call-desk/`:

- `privy-trading-policy-review.json`: full candidate, provider ID and limitations.
- `privy-delegation-receipt.json`: written only after the owner grants access.
- `privy-live-authorization.json`: written only by owner-started live mode.

The policy permits selected `signTransaction` instructions for Jupiter
`route_v2`, native-SOL funding to the wallet's own WSOL account, associated token
accounts, native sync, account closure back to the wallet, and compute budget.
It denies message signing and key exports. Other RPC methods have no allow rule.
Only this program/partial-account restriction is provider-side.

**The $2 size, $30 gross buys / 15 entries per IST day, buy output ownership,
sell source quantity and associated-account ownership rely on the application.**
This policy alone cannot prevent misuse of stolen bot credentials, including a
Jupiter swap with an output sent elsewhere. Do not treat it as a cryptographic
$30/day spending cap or an arbitrary-transfer-proof grant. The launcher asks
for explicit acceptance of this limitation before it applies the grant.

Privy cannot resolve address policy conditions through lookup tables. The
executor therefore checks that critical policy accounts are static and rejects
incompatible quotes before signing. It never falls back to a broader policy.
Routes other than `route_v2` are currently rejected by this reviewed policy.

## Runtime behavior

- Only new calls created after owner activation are eligible; age limit 5 minutes.
  Source polling remains about 60 seconds with partial profile coverage.
- $2 gross purchases, at most $30 / 15 entries per Asia/Kolkata day. Selling does
  not replenish the budget. Quote USD valuation is not an independent oracle.
- After chain confirmation, queue a Pump call with a public source shoutout and
  the unique original call link. The browser checks holding eligibility.
- Publication requires an own-account permalink and matching source links.
  A success toast alone does not count. Interrupted submissions are not retried.
- Verified publications reach the dashboard and start paper tracking at
  verification time. Discord reports remain separate from public posts.
- Publisher heartbeat expires after 30 seconds. Missing/failed publishing stops
  new entries. Target exits continue independently while the trade worker runs.
- Sell the newly acquired quantity at a sampled +10% price target. No stop or
  time exit is configured. A target does not guarantee execution or net profit.
- No custom fee, rent-amount or slippage cap was added. Rent close authority is
  checked, but refunds require zero balances; automatic rent cleanup is absent.

Ctrl+C stops the worker and disables its activation. **Existing open positions
then need attention; stopping is not liquidation.** Uncertain publication or
transaction records require inspection before a restart; never reset them just
to make the worker run.

## Verification completed

Automated fixture tests cover budget/deduplication, transaction validation,
policy comparison, ALT incompatibility, publisher eligibility and lost replies,
source-link preservation, heartbeat isolation and dashboard publication records.
A fresh unsigned ~$2 mainnet quote passed simulation. Real signing, broadcasting,
public Pump submission and an automated target sell remain operator verification.

Sources: [Privy ALT limitations](https://docs.privy.io/controls/policies/example-policies/solana#address-lookup-tables-alts),
[IDL constraints](https://docs.privy.io/controls/policies/example-policies/solana-idls),
[Jupiter order and execute](https://developers.jup.ag/docs/swap/order-and-execute).
