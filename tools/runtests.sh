#!/bin/sh
# Run every test level (levels/test_*.json) through tools/leveltest.sh in
# MAME (windowed, headless, host mouse ignored) and summarise.
# Full output per level: .mametest/run_<name>.txt
# Usage: tools/runtests.sh [levels/test_x.json ...]
cd "$(dirname "$0")/.."
[ $# -eq 0 ] && set -- levels/test_*.json
pass=0; fail=0; failed=""
for level in "$@"; do
    name=$(basename "$level" .json)
    printf '%-14s ' "$name"
    if PROBE_TIMEOUT=400 tools/leveltest.sh "$level" > ".mametest/run_$name.txt" 2>&1; then
        echo "PASS"; pass=$((pass + 1))
    else
        echo "FAIL  (see .mametest/run_$name.txt)"; fail=$((fail + 1)); failed="$failed $name"
    fi
done
echo "$pass passed, $fail failed${failed:+:$failed}"
[ $fail -eq 0 ]
