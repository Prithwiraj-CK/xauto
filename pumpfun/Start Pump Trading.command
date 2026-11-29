#!/bin/zsh -l
# Opens the owner-controlled page. Does not grant signing or start trading.
set -eu
umask 077
TASK_ROOT="${0:A:h}"
if ! curl --silent --fail http://127.0.0.1:8792/api/state >/dev/null; then
  python3 "$TASK_ROOT/owner_controls.py" > "$TASK_ROOT/data/owner-controls.log" 2>&1 &
  for ATTEMPT in {1..20}; do
    if curl --silent --fail http://127.0.0.1:8792/api/state >/dev/null; then break; fi
    sleep 1
  done
fi
open http://127.0.0.1:8792/
