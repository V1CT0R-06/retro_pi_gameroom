#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "${1:-}" == --dry-run ]]; then
 exec python3 scripts/optimize_card.py "$@"
fi
# Invoke authorization directly from Terminal, not from a Python subprocess.
python3 scripts/optimize_card.py --prepare-launch "$@"
card_update_status=0
osascript build/card-performance/run.applescript > build/card-performance/update.log 2>&1 || card_update_status=$?
cat build/card-performance/update.log
exit "$card_update_status"
