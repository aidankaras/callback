#!/usr/bin/env bash
#
# Apply one mutation to a source file, run the unit suite, and restore.
#
#   scripts/mutate.sh <file> <old text> <new text> <label> [test path, default tests]
#
# A surviving mutation is a gap in the tests, provided that:
#
# 1. `__pycache__` is cleared first. Python takes a cached module as current from
#    the source's size and its mtime in whole seconds, so a mutation of the same
#    length, tested within a second, runs the old code and seems to survive.
#
# 2. The mutant parses. A syntax error fails the suite without changing a behaviour.
#
# 3. The restore is verified, from a copy: `git checkout` does nothing for an
#    untracked file.
#
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

file="$1"; old="$2"; new="$3"; label="$4"; tests="${5:-tests}"
backup=$(mktemp)
cp "$file" "$backup"

python3 - "$file" "$old" "$new" <<'PY' || { cp "$backup" "$file"; rm -f "$backup"; exit 1; }
import pathlib, sys
path = pathlib.Path(sys.argv[1])
text = path.read_text()
found = text.count(sys.argv[2])
if found != 1:
    sys.exit(f"target appears {found} times, expected exactly 1")
path.write_text(text.replace(sys.argv[2], sys.argv[3]))
PY

find . -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null

if ! python3 -m py_compile "$file" 2>/dev/null; then
  cp "$backup" "$file"; rm -f "$backup"
  find . -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null
  printf '%-46s %-16s %s\n' "$label" "INVALID" "mutant does not parse; not a behaviour change"
  exit 0
fi

# A mutant that loops forever is detected, not a survivor; the timeout turns
# a hang into a result instead of leaving the mutant on disk indefinitely.
output=$(timeout "${MUTATE_TIMEOUT:-300}" uv run pytest "$tests" -q -p no:cacheprovider 2>&1)
status=$?
result=$(printf '%s\n' "$output" | tail -1)
[ "$status" = 124 ] && result="TIMEOUT (killed: the mutant hangs)"

cp "$backup" "$file"
if ! cmp -s "$file" "$backup"; then
  echo "FATAL: could not restore $file"; rm -f "$backup"; exit 1
fi
rm -f "$backup"
find . -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null

[ ${#old} -eq ${#new} ] && shape="size-preserving" || shape="size-changing"
printf '%-46s %-16s %s\n' "$label" "$shape" "$result"
