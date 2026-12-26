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
# a `.venv` that is not the person's own.
#
# If none runs, `without_python` at the end decides, by a rule short enough to check
# by reading. With facts on file, or no way to tell, every call is refused (exit 2):
# a guard that could not start must not read as one that allowed the write. With no
# facts yet there is nothing confirmed to protect, and refusing everything would stop
# work in every other project of someone who has just installed the plugin; so only a
# call whose text names callback, or could, is refused. It does not try to work out
# which file a path means: the Python guard does that, and a shell copy of it would
# always miss a spelling. `onFailure` in hooks.json asks Claude Code to refuse
# on a crash or a timeout too, in the versions that know the field.
#
# Shell builtins only up to there, so a PATH holding nothing but an interpreter still
# works. The probe must print, not merely exit 0: a stub that runs nothing also exits 0.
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

refuse() {
    echo "blocked by callback write guard: no Python 3.10+ found to run it. $1 $advice" >&2
    exit 2
}

# Refuses unless folder $1 can be seen to hold no facts file.
no_facts_in() {
    if [ -e "$1/facts.yaml" ] || [ -h "$1/facts.yaml" ]; then
        refuse "Your confirmed facts cannot be guarded without it, so every write and command is refused until there is one."
    fi
    if [ -d "$1" ]; then
        [ -r "$1" ] && [ -x "$1" ] && return
    elif [ ! -e "$1" ] && [ ! -h "$1" ]; then
        # Not there. That can only be believed of a folder whose parent can be searched.
        [ -d "${1%[/\\]*}/" ] && [ -x "${1%[/\\]*}/" ] && return
    fi
    refuse "It cannot tell whether $1 holds confirmed facts, so every write and command is refused."
}

without_python() {
    LC_ALL=C
    export LC_ALL
    # 1. Where the facts would be. A folder this cannot place is one it cannot tell about.
    name=callbac
    if [ -n "$CALLBACK_HOME" ]; then
        data=${CALLBACK_HOME%[/\\]}
        full=$data
        if [ "$OS" = Windows_NT ]; then full=${data#[A-Za-z]:}; fi
        case $full in [/\\]*) ;; *) refuse "CALLBACK_HOME is not a full path." ;; esac
        if [ "$OS" = Windows_NT ] && [ "$full" = "$data" ]; then
            refuse "CALLBACK_HOME names no drive."
        fi
        name=${data##*[/\\]}
        case $name in
            '' | *[!A-Za-z0-9._\ -]* | *. | *' ') refuse "CALLBACK_HOME has a name it cannot read." ;;
        esac
        no_facts_in "$data"
        name="callbac|$(printf %s "$name" | tr '[:upper:]' '[:lower:]')"
    else
        [ -n "$HOME" ] || refuse "HOME is not set, so it cannot tell where your facts are."
        no_facts_in "$HOME/.callback"
        # On Windows this, not HOME, is where Python looks.
        if [ "$OS" = Windows_NT ]; then no_facts_in "${USERPROFILE:-?}/.callback"; fi
    fi
    # The plugin's own files are known by name too, so the name must be in their path.
    root=$(cd -P "$here/.." 2>/dev/null && pwd -P | tr '[:upper:]' '[:lower:]')
    case $root in *callback*) ;; *) refuse "The plugin is in a folder not named callback." ;; esac

    # 2. No facts. Every place the whole call names callback or the data folder, or could:
    # the last letter is left off because macOS reads the Kelvin sign as a k; what is not
    # ASCII goes, since macOS skips some of it in a name; so do quotes and backslashes,
    # which a shell takes out of a word. What is left of \u is a JSON escape that can spell
    # any letter, and on Windows ~1 is the short form of any name.
    if [ "$OS" = Windows_NT ]; then name="$name|[a-z0-9]~[0-9]"; fi
    found=$(tr '[:upper:]' '[:lower:]' | tr -d "\`'\200-\377" | sed 's/\\\\//g; s/\\"//g' |
        grep -a -o -E "\"tool_name\"|\\\\u|$name")
    # The call's one "tool_name" must turn up, or this did not read a call at all.
    if [ "$found" = '"tool_name"' ]; then exit 0; fi
    refuse "Until there is one, a call that names callback, or that it cannot read, is refused."
}
without_python
