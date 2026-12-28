# Installing callback

callback is a plugin for [Claude Code](https://code.claude.com/docs/en/setup). It works the same on
Windows, macOS and Linux.

## Install

Open a terminal and start `claude`. If it asks **"Trust this folder?"**, "No, exit" is already chosen, so Enter alone
quits. If you trust what is in the folder, press the down arrow, then Enter. Then type:

```text
/plugin install callback --marketplace aidankaras/callback
```

It may install at once. If it asks something first:

- **"Add marketplace?"** Press `y`.
- **For whom to install.** "Install for you (user scope)" is already chosen. Press Enter.

If your Claude Code is older than 2.1.275, that line gives an error. Type these two instead:

```text
/plugin marketplace add aidankaras/callback
/plugin install callback@callback
```

Better, update Claude Code first (`claude update`). Before version 2.1.295, a write guard that crashes
or runs out of time lets the write through instead of refusing it.

Then quit Claude Code and start it again. The first start downloads what callback runs on, about
80 MB, once. After that, ask Claude to tailor your resume to a job posting.

### What it needs

callback runs on **uv**, a free tool that fetches the right Python and packages and keeps them apart
from anything else on your computer. You do not need to install Python. If you don't have uv, callback
tells you when Claude Code starts. To install it, open a terminal and run one line:

- **Windows** (PowerShell): `winget install --id=astral-sh.uv -e`
- **macOS and Linux**: `curl -LsSf https://astral.sh/uv/install.sh | sh`

If your Windows has no `winget`, run
`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` instead.
[uv's own page](https://docs.astral.sh/uv/getting-started/installation/) lists other ways.

Then quit Claude Code, open a **new** terminal (an old one doesn't know about uv yet), start `claude`,
type `/mcp`, choose callback, then Reconnect. The last step matters: after a failed start, Claude Code
waits 15 minutes before it tries a plugin again, even in a new session.

Claude Code also needs [Git](https://git-scm.com/downloads) to fetch the plugin. On Windows, install
Git for Windows with its usual settings: callback's write guard runs in the Git Bash it brings.

## Update

In a terminal:

```bash
claude plugin marketplace update callback
claude plugin update callback@callback
```

Then start Claude Code again. You only get something new when callback's version number has changed.
Your facts and drafts are kept.

**From 0.1.0**, which ran from a clone: install callback as above, then start `claude` without
`--plugin-dir`. [What changed](../RELEASE_NOTES.md#coming-from-010) for you is in the release notes.

## Remove

In a terminal:

```bash
claude plugin uninstall callback@callback
claude plugin marketplace remove callback
```

The plugin's own files (about 140 MB) stay on the disk for at least two weeks, and longer if you have
no other plugin. To free the space now, delete the folder `.claude/plugins/cache/callback` in your home folder.

This leaves your own data: your facts, drafts and applications are in the folder `.callback` in your
home folder (or wherever `CALLBACK_HOME` points). Delete that folder yourself if you want them gone.
There is no undo.

## What each message means

**"callback cannot start: it needs uv, a free tool that runs it, and uv is not installed."**
Install uv with the line above for your system.

**"callback cannot start: uv is installed, but Claude Code was opened before it was and cannot find
it."** Quit Claude Code, open a new terminal, start `claude`, type `/mcp`, choose callback, then
Reconnect.

**"callback is setting itself up for the first time."** Nothing is wrong. On a slow connection the
download can take longer than the 30 seconds Claude Code waits, and it then shows callback as failed
while the download goes on. Give it a few minutes, then use `/mcp` and Reconnect.

**"blocked by callback write guard: no Python 3.10+ found to run it."** callback checks every file
Claude writes and every command it runs, so that only you can change your confirmed facts. Without
Python it can't check. If you have facts on file, it refuses every write and command, in every project,
until that is fixed. If you have none yet, it refuses only what mentions callback.
- If the message goes on to say uv is not installed, install uv as above.
- If it says "uv is getting one for callback", wait a minute and try again. If it comes back, run
  `uv python install 3.12` in a terminal.
- To work on something else first, run `claude plugin disable callback@callback` and start Claude
  Code again. `claude plugin enable callback@callback` turns it back on.

**"blocked by callback write guard:"** and another reason. The guard is working: Claude tried to
change something only you or callback may change. The message says what to do instead.

**"blocking because Git Bash wasn't found"** or **"failed; blocking because onFailure is "block""**.
The guard could not run, so the write was refused. On Windows, install Git for Windows and start Claude
Code again. If you have it, remove callback and install it again.

**"Skipping connection (recent failure cached ...)"** in `/mcp`. callback failed to start less than 15
minutes ago. Choose Reconnect.

**"Failed to clone marketplace repository"**. Claude Code could not fetch callback from GitHub. Check
that `git --version` prints a version in a terminal, and that you can open
<https://github.com/aidankaras/callback> in a browser.

**callback is shown as failed in `/mcp` and none of these fits.** In a terminal, run
`claude --debug-file callback-log.txt`, close it again, and look in that file for lines with
`callback`. If you [report it](https://github.com/aidankaras/callback/issues), copy those lines only:
the rest of the file can hold parts of your conversation.
