# Pump.fun Call Desk

Private local dashboard, prospective paper ledger, public-call monitoring and Discord breakdowns. Owner rule from 29 November 2026: publish calls only on Pump.fun and trade from its linked wallet. X publishing, like-scroll and MEGA are disabled for this workflow. See AGENTS.md.

## Current capabilities

| Component | Status |
| --- | --- |
| Local dashboard and SQLite ledger | Implemented; observed running on the owner's Mac |
| Seven source profiles | Polled approximately every 60 seconds; partial position-linked coverage |
| Public shoutouts | Included in generated drafts |
| Discord webhook outbox | Implemented; setup and research reports delivered and read back |
| Paper simulation | $2 positions, 10% price target, costs and entry delay included |
| X publishing, scroll and MEGA | Disabled by the Pump-only rule; historical records retained |
| Automatic Pump publication | Browser publisher and verified-receipt queue implemented and fixture-tested; real submission pending owner login/start |
| Live buys and sells | Disabled; wallet ownership repaired. Owner launcher and execution code staged. Restricted policy schema accepted but not attached; first live cycle unverified |
| Jupiter | One owner-signed ~$2 cCAT buy observed; Pump holding gate unlocked |

The dashboard starts with no publications or paper trades. Earlier winners are baseline research, never presented as our own historical performance.

For owner-controlled live setup, read [LIVE_SETUP.md](LIVE_SETUP.md).

## Run locally

From the repository root, using Python 3.9 or later:

```sh
python3 pumpfun/server.py
```

Open **http://127.0.0.1:8787**. It binds only to loopback. No external service receives dashboard data except explicitly configured Discord notifications. Runtime state is stored in the ignored `pumpfun/data/` directory.

Edit `pumpfun/config.json` before starting to change simulation assumptions or the watchlist. Each paper position saves its own rule snapshot.

## Discord

Create `~/.config/sinclair-call-desk/discord_webhook` containing your webhook URL. Set its directory permissions to `700` and the file to `600`. Do not put the URL in source, shell history, screenshots, commits, or the dashboard.

The outbox reports fresh source calls, their evidence and drafts, recorded publication URLs, paper entries/exits, source monitoring issues, and completed scroll cycles. Mentions are disabled. Event keys prevent normal duplicate sends. A timeout or interrupted send is marked uncertain for operator inspection; explicit HTTP rejections use backoff.

Webhook credentials, Discord receipts, source polling records, databases, wallet sessions, and logs are intentionally absent from this repository.

## Paper accounting

Defaults: $1,000 starting demo bankroll; $2 per call; 30-second entry delay; estimated 1% fee and 1% slippage per side; 1.1× price target; 0.7× stop; 24-hour time exit; $10,000 minimum observed pair liquidity.

The stop and time exit are **paper assumptions**, not authorized live trading rules. A 10% price rise is not 10% net profit. Quotes are sampled: gaps can worsen fills, and movements between samples can be missed. No eligible fill within five minutes after the entry delay is marked unfilled. Positions consume demo bankroll capacity. Older source peaks never supply a simulated entry.

After posting and checking the real public URL, record it immediately:

```sh
python3 pumpfun/server.py --record SOURCE_CALLOUT_ID x https://x.com/SinClair_0000/status/TWEET_ID
python3 pumpfun/server.py --record SOURCE_CALLOUT_ID pump 'https://pump.fun/coin/MINT?highlight_callout=CALLOUT_ID'
```

These commands record an operator attestation; they do not publish or independently verify the post. X timestamps are decoded from the ID and must be within ten minutes. Pump time is the time of attestation. One paper position is created on the signal's first publication across either platform.

## Historical X scroll integration (disabled)

Install the optional dependency:

```sh
python3 -m pip install -r pumpfun/requirements.txt
```

The integration uses the root `run_daily.py`, `scheduled_run.py`, `x_actions.py`, and an existing authorized Telegram session at `out/telegram.session`. Existing credential setup remains outside this section.

```sh
python3 pumpfun/scroll_worker.py
```

Run that command every five minutes using your local scheduler. `XAUTO_ROOT` can point at another configured xauto checkout. No active recorded X publication means no X/Telegram action. Do not run competing legacy Orbit promotion jobs against the same session.

The following old command is retained for documentation; it now rejects registration while Pump-only mode is active:

```sh
python3 pumpfun/scroll_worker.py --add 'https://x.com/SinClair_0000/status/TWEET_ID' --hours 4
python3 pumpfun/scroll_worker.py --list
```

The saved cutoff survives restarts. Repeating registration does not extend it. Explicit windows override the normal five-hour publication window. The worker checks proxy connectivity before X actions and waits without paid X calls while the proxy is unavailable; expiration still applies.

Active tweets rotate through one group-wide cadence. The worker covers ten new member links after the latest share, likes/reacts, then shares one eligible tweet. Each tweet expires five hours after its own X publication. Candidate sets and uncertain external writes remain durable. The wrapper reuses the included `integrations/orbit.py` snapshot from the running bot; it does not install or enable MEGA jobs.

## Pump and Jupiter limitations

The owner's signed-in Pump composer required a holding worth at least $1 of each called coin. On 28 November 2026 the owner signed a 0.0283 SOL cCAT buy through Jupiter. Pump showed $1.99 spent and approximately $1.97 held, and its callout button became enabled after test text was entered. The draft was cleared without publishing. This verifies the holding gate for this token and account, not successful callout submission or every token.

Jupiter quote-only requests succeeded for two researched PumpSwap tokens before that manual purchase. This does not establish routes for brand-new bonding-curve tokens or unattended execution. The connected browser wallet requires approvals; it is not a server signing connection. Jupiter requires a wallet signature. No private keys or seed phrases are loaded by this project. Jupiter Trigger V2 currently documents a $10 minimum, so the proposed $2 exit needs a regular swap submitted by a price watcher and authorized signer. That live execution path is not implemented.

## Checks

```sh
python3 pumpfun/test_paper.py
python3 pumpfun/test_notify.py
```

Tests use temporary databases and a small public parser fixture. They do not post, sign, buy, sell, or alter the live ledger. Research outputs can be rebuilt from the frozen compressed snapshot with:

```sh
python3 pumpfun/research/2026-11-28/build_report.py
```

See [caller research](research/2026-11-28/research_notes.txt), [comparison CSV](research/2026-11-28/caller_comparison.csv), and [Jupiter feasibility](research/jupiter-2026-11-28/feasibility.txt). These are dated snapshots, not current recommendations.

## Turnkey setup

Service API credentials remain outside this repo at `~/.config/sinclair-call-desk/turnkey.env`, mode 600. They are not wallet private keys. Never put wallet keys or seeds in that file.

```sh
npm ci --prefix pumpfun/signing --ignore-scripts
node pumpfun/signing/check.mjs
```

The checker performs read-only API calls, verifies the configured user and rejects root credentials. It prints only a sanitized status report. `init-import.mjs` requests an encrypted import challenge after the same identity check; it neither accepts nor submits wallet key material and currently fails with API permission code 7 until the owner grants import access. No server signer, buy/sell executor or automatic Pump publisher is implemented by these setup tools.

### Encrypted import bridge (setup only)

```sh
node --test pumpfun/signing/import-server.test.mjs
node pumpfun/signing/import-server.mjs
```

The setup bridge binds only to `127.0.0.1:8788`. It uses the official `@turnkey/iframe-stamper` 2.11.1 with `https://import.turnkey.com`; the parent page has no wallet-key input and requests encrypted frame output only. Server POSTs require the exact host, same origin, JSON content type and a random setup nonce. The service API credential stays server-side outside the repository. No request bodies or raw SDK errors are logged.

The owner must first authenticate the two approved import-only policies in Turnkey. The bridge then prepares an import challenge, and the owner personally completes the cross-origin frame and import submission. Do not inspect or capture the filled frame. Successful import is checked against the established Pump public address; a mismatch keeps signing disabled. The bridge never enables trading. An uncertain submission is not retried automatically. The localhost request-boundary tests passed; a real encrypted import remains unverified.

## Execution preparation, 29 November 2026

`execution.py` implements atomic SQLite reservations for $2 gross buys, a $30
/ 15-entry IST-day cap, source-age and arming checks, durable duplicate
protection, and uncertain-send accounting. A sell does not free the buy budget.
Only confirmed chain failure can release an attempted buy's reservation.
Unresolved prior-day submissions block new-day reservations. Reconciliation
after midnight carries the charge into the new day conservatively; an old-day
reservation cannot begin submission on the new day.
The +10% price predicate adds no live stop or time exit. This is a tested guard
module, **not a connected live executor**. No signature or broadcast occurs.

The source monitor now marks calls older than five minutes as `expired` before
notification generation. Calls stay in the historical ledger. Execution must
still re-check freshness at action time; a `ready` label alone is insufficient.

`signing/privy/inspect-transaction.mjs` reads unsigned wire structure. It does
not validate swap instructions, resolve lookup tables, prove destination
ownership, or authorize signing. The checked Jupiter order used three lookup
tables; no broad program-only policy was granted. Frozen public metadata and
remaining blockers are in
`research/jupiter-2026-11-28/2026-11-29-execution-preflight.json`.

Privy app credentials remain outside the repo. Owner authorization belongs in
`~/.config/sinclair-call-desk/privy-owner.env`; future bot authorization belongs
in the separate `privy-signer.env`. Both templates are mode 0600. These are
Privy P-256 authorization credentials, never Solana wallet private keys. The
owner credential must not be loaded into the future trading worker. Neither
key is created or granted wallet access by these templates. The current wallet
remains ownerless in Privy with an app-managed deny-all policy until the owner
control model is explicitly configured. App credentials can change that setup
policy; they are not yet least-privilege runtime credentials.

The requested automatic publisher is also separate: Pump's documented API
scopes are read-only, with no public write, trading or on-behalf-of scope.
A logged-in browser is not evidence of an unattended publishing integration.

Tests: `python3 -m unittest discover -s pumpfun -p 'test_*.py'`. Includes racing
workers, restart persistence, IST midnight, no-budget-reuse after closes and
uncertain sends, stale/pre-arming calls, and the stale monitor queue regression.

Privy credential setup requires the owner to create two distinct authorization
keys in the AutoTrade app's **Keys and quorums** page:

- `Sinclair owner`: save its quorum ID as `PRIVY_OWNER_QUORUM_ID` and its
  authorization private key as `PRIVY_OWNER_AUTHORIZATION_KEY` in
  `privy-owner.env`.
- `Sinclair bot`: save its quorum ID as `PRIVY_SIGNER_QUORUM_ID` and its
  authorization private key as `PRIVY_SIGNER_AUTHORIZATION_KEY` in
  `privy-signer.env`.

Do not grant either key wallet permissions merely to create the credentials.
Never put the Solana wallet key in these files. The owner must perform new
credential creation and secret entry without agent observation.

Owner cost decision, 29 November 2026: no custom live fee or slippage caps.
Null caps now explicitly mean uncapped only when `costs_authorized` is true.
Account rent still requires verified recoverability to the same wallet.
The existing quote metadata does not establish that; account ownership, close
authority and recovery destination validation remain unimplemented. No
automatic account cleanup or guarantee of rent recovery has been claimed.
These settings do not change the paper simulation's estimated fees/slippage.

Authorization credential update, 29 November 2026: at the owner's explicit
request to handle setup, two distinct P-256 API authorization keys were generated
locally with Node crypto, saved directly in the separate mode-0600 credential
files, and registered through Privy's documented `/v1/key_quorums` API. Independent
GET requests verified each registered public key, threshold 1, and no extra
members. No private value was printed or committed. No Solana wallet key was
accessed. Earlier instructions asking the owner to create these manually are
now superseded; the browser-only credential handoff was avoided by using the
authorized API setup route. Neither quorum has been assigned wallet access.
The wallet's deny-all policy and zero delegated signers were re-verified.

## Latest execution status

See `signing/privy/README.md` and the frozen execution-stage report. On
29 November 2026, 50 tests passed (29 workflow, 6 Privy account, 15 Node).
A fresh unsigned buy preview passed at approximately $2. A complete live
cycle was not run. Privy refused wallet-owner assignment through REST and SDK
while accepting the owner's signed policy update. Its dashboard also disabled
the wallet ownership and signer controls. This is a concrete unresolved
provider restriction, not a request for the owner to re-enter credentials.

Default `python3 pumpfun/trade_worker.py` is read-only. The staged coordinator
requires reviewed owner activation, configured wallet/signing policy, and a
working Pump publisher before live mode. Those requirements are not satisfied.
No activation file, live LaunchAgent, or delegated signing grant was created.
Rent accounts are checked for ownership/close authority during simulation;
automatic cleanup is not implemented and recovery is not guaranteed.

The unchanged legacy scroll cutoff test reproduced a fractional-microsecond
rounding failure with a frozen clock at 1795944851.0000007. Its boundary fixture
now uses an exact whole second. X/scroll/MEGA remain disabled; no production
scroll behavior was changed.


### Publisher reliability, 3 December 2026

Connector 0.1.7 accepts Pump's current signed-in account menu (account name plus
short wallet, without `@`) while still requiring the exact own-profile link.
The owner page reports the installed connector version. Reload the prepared
extension and reconnect the Pump tab after updating extension files.

Remote account checks and copy enrichment no longer hold the connection lock.
Enrichment also runs outside the execution database write transaction; the
publisher rechecks the confirmed, open position and competing claims afterwards.
A failed or ambiguous claim clears readiness immediately. Existing uncertain
posts are still reviewed rather than retried blindly.

Copywriting uses one bounded model attempt, parallel coin lookups, and a
coin-focused factual fallback. Historical source market caps are kept separate
from current quotes. The fallback does not invent rising volume or attention.
The writer cannot veto an otherwise positive signal. The existing explicit
negative-call screen remains in detection and execution.

The worker records distinct entry refusal reasons as `execution_audit` events
named `entry_skipped`, including publisher unavailability. These events do not
reserve money or change the entry/exit rules. Older omissions cannot be assigned
a historical reason when no audit record existed.

Restarting owner controls can stop its supervised live worker. Check actual
wallet holdings first; after a restart, only the owner may click Start again.
Never activate the worker from a deployment script. Validate a new publication
through its own Pump callout URL, rather than treating a source alert or passing
fixture as evidence of live publication.


Connector 0.1.8 additionally verifies the signed-in topbar Portfolio link plus
its visible connected-account badge on coin pages. The profile link must point
exactly to Sinclair6969; feed links, hidden controls, and signed-out controls
cannot satisfy it. This removes reliance on opening the Account menu, which
0.1.7 still needed when avatar labels were blank. The live coin-page layout is
covered by a regression fixture that fails on 0.1.7. A preparation test stops
before posting; it does not establish a successful live publication.


Connector 0.1.9 recovers a closed connected tab only when a replacement tab is
on Sinclair6969's own profile and supplies the exact expected wallet proof.
It requires a previous owner-selected tab, verifies that tab no longer exists,
and refuses recovery while any publication task is pending. Concurrent recovery
checks are serialized. A live connected tab cannot be displaced by another tab.
This addresses lost bindings after closing/reopening a Pump tab; it does not
remove the requirement that Chrome and the signed-in Pump page are running.
Connection errors are logged once per distinct code rather than silently lost.

Connector 0.1.10 bounds local bootstrap requests to 5 seconds and other broker
requests (including JSON body reads) to 40 seconds. Broker subprocesses already
have a 30-second deadline. A hung fetch previously left the content script busy
forever; timeout now releases that request so a later tick can run. It does not
erase pending publication state, retry a submit, or treat timeout as success.
The same stalled-header/body fixture fails on 0.1.9 and recovers on 0.1.10.
This is not evidence that every live outage came from a stalled fetch. Browser
loading, signed-in identity, network and host uptime remain dependencies.

Public callout evidence (5 December): the writer leads with a specific meme or
fetched post, then current market cap when available. It appends the exact original
X post URL outside the LLM response and selects that post's original media even if
the writer times out or declines an image. A text-only post retains its URL; we do
not fabricate a tweet screenshot. The extension's existing image upload path is
best-effort; selecting a proof URL does not establish that Pump accepted the image.
Followed callers' names (all configured watchlist names), profiles and callout
tracking links remain private. This applies to generated copy, fallback copy and
evidence posts. Private thesis text is unverified context, not factual news.

`examples/evidence-copy-comparison.json` records old/new fallback output on the
same two public-data snapshots. Both writer attempts use the same forced timeout.
The live Codex writer also hit its 12-second timeout during verification; no claim
is made that the prompt alone fixes that provider latency. The evidence-preserving
fallback is available regardless. No trading or eligibility rules change.

Copy quality gate (5 December): ticker/name plus market cap, or "a meme position",
is no longer a public call. If no readable post, useful coin description or specific
meme context is available, the writer is skipped and that publication task enters
`copy_review`. Its existing position is managed normally. A held copy creates no
publication attempt and does not set the broker's global publication-blocked flag.
It is not automatically retried or retroactively published after the position closes.

`pump_copy_diagnostics` in the execution database records the sanitized writer
outcome, elapsed milliseconds, evidence availability and hold reason. Timeouts,
invalid JSON and rejected copy remain distinct. It stores no raw provider errors,
prompts or credentials. Each hold queues one private notification through the
existing Discord outbox. The queue also rejects the old generic text if rewriting
fails, so a subprocess failure cannot silently restore filler.

`examples/fifi-copy-quality-replay.json` compares the old publish decision with
the new hold on identical frozen FIFI inputs. Real images and exact original post
links are retained on evidence-backed fallback calls; unsupported stories and
synthetic screenshots are never used to fill missing context. This gate does not
change buy size, entry eligibility or exit rules. A quality hold is not a failed trade.

Closed identity-stage publication failures are retired with reason
`POSITION_CLOSED_PRE_SUBMIT` and their prior attempt is preserved. This applies
only to `blocked` attempts with no receipt URL, the exact identity-stage error,
and a confirmed closed position. It never republishes the old call. Open positions,
other UI failures, and uncertain/submitting attempts retain their review gate.
Fetched reaction-only posts such as "Big if true" no longer supply a fallback
thesis without additional specific context.

Sell recovery (5 December): a bridge rejection that explicitly says nothing was
signed/submitted, with no journal lock, receipt or signed file, is a blocked
attempt rather than an uncertain transaction. The position returns to the
unchanged +10% price watcher. Retries get separate job IDs and wait 60 seconds,
then 120, 240, etc., capped at one hour. Interrupted/signing/unknown outcomes
remain locked and are never automatically resubmitted. Legacy recovery accepts
only the two observed pre-signing error shapes and preserves their audit trail.

Mint freeze checks still reject input/output freezable mints and any new
freezable intermediate ATA rent. They no longer reject a swap solely because an
already-existing intermediate ATA's mint has a freeze authority. Ownership,
exact tracked token debit, SOL proceeds, extensions and new account rent checks
still apply. The current HEDGE preview needs a new USDC ATA and therefore remains
blocked by the owner's recoverable-rent requirement; do not label it fixed or
weaken that requirement silently. NO previews can validate, but actual execution
still requires the existing target and owner-started worker.

After deploying `trade_worker.py`, the owner must Stop trading worker and then
Start real-money trading at http://127.0.0.1:8792 to load it. Deploying a Python
file does not hot-reload the running coordinator. Agents do not invoke the
owner-only activation flow. This restart does not re-grant wallet permissions.
