#!/bin/zsh -l
# Interactive owner launcher. Agents must not run or answer these prompts.
set -eu
umask 077
if [[ ! -t 0 ]]; then
  print 'Open this launcher yourself in Terminal. Interactive review is required.'
  exit 1
fi
TASK_ROOT="${0:A:h}"
cd "$TASK_ROOT/signing/privy"
command -v node >/dev/null || { print 'Node.js 22.13 or later is required.'; exit 1; }
command -v python3 >/dev/null || { print 'Python 3 is required.'; exit 1; }
node owner-setup.mjs --status --root "$TASK_ROOT"
print '\nPump calls use Sinclair6969 and the wallet ending noHL. Jupiter executes trades.'
print 'Press Enter to open the dedicated Pump login window. Sign in, then close that Chrome window.'
read -r OWNER_LOGIN
node pump-publisher.mjs --login --root "$TASK_ROOT"
print '\nPOLICY REVIEW: program restrictions are provider-side; spending and destination limits depend on our application.'
print 'The policy alone cannot prevent misuse of stolen bot credentials, including sending swap output elsewhere.'
print 'Review LIVE_SETUP.md and ~/.config/sinclair-call-desk/privy-trading-policy-review.json.'
print 'Type GRANT to configure this delegation, or anything else to stop. This step does not start trading.'
read -r OWNER_GRANT
[[ "$OWNER_GRANT" == 'GRANT' ]] || exit 0
node owner-setup.mjs --grant-reviewed-policy --accept-application-enforced-limits --root "$TASK_ROOT"
node pump-publisher.mjs --live --root "$TASK_ROOT" &
PUBLISHER_PROCESS=$!
cleanup(){ kill "$PUBLISHER_PROCESS" 2>/dev/null || true; }
trap cleanup EXIT
PUBLISHER_OK=0
for ATTEMPT in {1..30}; do
  if ! kill -0 "$PUBLISHER_PROCESS" 2>/dev/null; then break; fi
  if python3 - "$TASK_ROOT" <<'PY'
import json,sys,time
from pathlib import Path
try:
 r=json.loads((Path.home()/'.config/sinclair-call-desk/pump-publisher-readiness.json').read_text())
 ok=r.get('ready') is True and r.get('root')==sys.argv[1] and 0<=time.time()-r['checked_at']<=15
except Exception:ok=False
sys.exit(0 if ok else 1)
PY
  then PUBLISHER_OK=1; break; fi
  sleep 1
done
[[ "$PUBLISHER_OK" == 1 ]] || { print 'Publisher did not verify the account. Trading remains off.'; exit 1; }
print '\nREAL MONEY: $2 entries; $30 gross buys / 15 entries per IST day; +10% price sell target.'
print 'Fees and slippage are additional. No live stop/time exit. First live cycle remains unverified.'
print 'Ctrl+C stops the worker; it does not sell open positions.'
print 'Type START to begin, or anything else to stop without trading.'
read -r OWNER_START
[[ "$OWNER_START" == 'START' ]] || exit 0
node owner-setup.mjs --start-live --accept-application-enforced-limits --root "$TASK_ROOT"
