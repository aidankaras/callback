#!/bin/sh
# Start the write guard with the first Python 3.10+ that actually runs.
#
# A hook command that names one interpreter fails open wherever that name is
# missing: Claude Code reads exit 127 ("command not found") as a hook error, not
# a refusal, and lets the tool call through. `python3` is absent on a stock
# Windows install, and `python` on some POSIX ones, so each name is tried in
# turn and probed before it is trusted (Windows' Store alias for `python3`
# exists on PATH but only prints an install hint). If none runs, the call is
# refused (exit 2): a guard that could not start must not read as one that
# allowed the write.
#
# Builtins only, so a PATH holding nothing but an interpreter still works. The
# probe must print, not merely exit 0: a stub that runs nothing also exits 0.
# On Windows the plugin root can arrive with backslashes.
case $0 in
    */*) here=${0%/*} ;;
    *\\*) here=${0%\\*} ;;
    *) here=. ;;
esac
for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1; then
        works=$("$candidate" -c 'import sys; print(sys.version_info >= (3, 10))' </dev/null 2>/dev/null)
        if [ "$works" = "True" ]; then
            exec "$candidate" "$here/write_guard.py"
        fi
    fi
done
echo "blocked by callback write guard: no Python 3.10+ found to run it (tried python3, python, py); install one or put it on PATH" >&2
exit 2
