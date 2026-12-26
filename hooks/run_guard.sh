#!/bin/sh
# Start the write guard with the first Python 3.10+ that actually runs; called
# as `run_guard.sh setup` when a session starts, say what callback is missing.
#
# A hook command that names one interpreter fails open wherever that name is
# missing: Claude Code reads exit 127 ("command not found") as a hook error, not
# a refusal, and lets the tool call through. `python3` is absent on a stock
# Windows install, and `python` on some POSIX ones, so each name is tried in
# turn and probed before it is trusted (Windows' Store alias for `python3`
# exists on PATH but only prints an install hint). After those, uv is asked for
# a Python it already has: uv downloads one for callback's own server, so a
# person with uv never installs Python. It is only asked, never told to
# download, because a hook that outlasts its timeout may not refuse; and only for
# one outside virtual environments, since the folder a session works in may hold
# a `.venv` that is not the person's own. If none
# runs, the call is refused (exit 2): a guard that could not start must not read
# as one that allowed the write. `onFailure` in hooks.json asks Claude Code for
# the same on a crash or a timeout, in the versions that know the field.
#
# Shell builtins only, so a PATH holding nothing but an interpreter still works.
# The probe must print, not merely exit 0: a stub that runs nothing also exits 0.
# On Windows the plugin root can arrive with backslashes.
case $0 in
    */*) here=${0%/*} ;;
    *\\*) here=${0%\\*} ;;
    *) here=. ;;
esac

# What to do about uv, in words that need no JSON escaping. Windows sets OS.
# Reconnecting is part of it: Claude Code does not retry a plugin's server for 15
# minutes after a failed start, not even in a new session.
uv_missing() {
    if [ "$OS" = Windows_NT ]; then
        install="in PowerShell, run: winget install --id=astral-sh.uv -e"
    else
        install="in a terminal, run: curl -LsSf https://astral.sh/uv/install.sh | sh"
    fi
    restart="Quit Claude Code, open a new terminal, start claude there, type /mcp, choose callback, then Reconnect."
    if [ -x "$HOME/.local/bin/uv" ] || [ -x "$HOME/.local/bin/uv.exe" ]; then
        missing="callback cannot start: uv is installed, but Claude Code was opened before it was and cannot find it. $restart"
    else
        missing="callback cannot start: it needs uv, a free tool that runs it, and uv is not installed. You do not need to install Python; uv gets it. First, $install   Then: $restart"
    fi
}

if [ "$1" = setup ]; then
    if ! command -v uv >/dev/null 2>&1; then
        uv_missing
        printf '{"systemMessage": "%s", "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "%s If the user asks for anything callback does, tell them this first."}}\n' "$missing" "$missing"
    elif [ ! -e "$here/../.venv/bin/callback-mcp" ] && [ ! -e "$here/../.venv/Scripts/callback-mcp.exe" ]; then
        # The server's first start downloads Python and callback's packages, and
        # Claude Code stops waiting for a server after 30 seconds. This copy of
        # the same step is not stopped with it, so a slow download still ends.
        uv sync --quiet --locked --no-dev --project "$here/.." </dev/null >/dev/null 2>&1 &
        printf '{"systemMessage": "%s"}\n' "callback is setting itself up for the first time (about 80 MB, once). If its tools are missing in a few minutes, type /mcp, choose callback, then Reconnect."
    fi
    exit 0
fi

try() {
    works=$("$1" -c 'import sys; print(sys.version_info >= (3, 10))' </dev/null 2>/dev/null)
    # Python on Windows ends the line with a carriage return, which some shells keep.
    case $works in True*) exec "$1" "$here/write_guard.py" ;; esac
}
for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1; then
        try "$candidate"
    fi
done
if command -v uv >/dev/null 2>&1; then
    found=$(uv python find --system --no-project --no-python-downloads '>=3.10' </dev/null 2>/dev/null)
    if [ -n "$found" ]; then
        try "$found"
    fi
    advice="uv is getting one for callback; wait a minute and try again. If this message comes back, run: uv python install 3.12"
else
    uv_missing
    advice=$missing
fi
echo "blocked by callback write guard: no Python 3.10+ found to run it. $advice" >&2
exit 2
