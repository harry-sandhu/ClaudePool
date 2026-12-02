# ClaudePool

*by DevinDespair*

[![Star on GitHub](https://img.shields.io/github/stars/harry-sandhu/ClaudePool?style=social)](https://github.com/harry-sandhu/ClaudePool)

Switch the **VS Code Claude Code extension** between multiple Claude accounts,
so you can move to a fresh account when one hits its usage limit.

It works by managing named "profiles" (each just a `CLAUDE_CONFIG_DIR`
directory) and pointing VS Code's `claudeCode.environmentVariables` setting
at the active one.

This repo doesn't come with any accounts pre-wired in, and it never touches
an existing `~/.claude*` directory unless you explicitly register it as a
profile. Each person installs it and logs into their own account(s).

## Prior art

Several community tools already do something similar via the
(undocumented) `CLAUDE_CONFIG_DIR` environment variable: `claude-switch`,
`ccswap`, `claude-account-switch`, `mcc`, `ccprofile`, `claudewho`, and
others. This one is intentionally small and dependency-free (plain
Python 3, no third-party packages).

## Install

```bash
git clone <this repo> claudepool && cd claudepool
./install.sh
```

This installs the files to `~/.local/share/claudepool` and adds two
launcher commands to `~/.local/bin`: `claudepool` (CLI) and
`claudepool-gui` (GUI). Make sure `~/.local/bin` is on your `PATH`.

The GUI needs Tkinter's system package: `tk` on Arch, `python3-tk` on
Debian/Ubuntu, bundled already on macOS/Windows Python installers.

## GUI

```bash
claudepool-gui
```

A small window listing your accounts. **+ Add Account** prompts for a
name and creates the profile; it then offers to open a terminal running
`claude` so you can log in right away. Select an account and use
**Login**, **Use in VS Code**, or **Remove**. It's a thin front end over
the same logic as the CLI below — nothing it does isn't also a `claudepool`
subcommand.

## Usage (CLI)

```bash
# Register a new profile. Without --dir, a fresh config dir is created
# under ~/.claudepool/profiles/<name>.
claudepool add work
claudepool add personal

# Or register an *existing* Claude config dir you already use:
claudepool add legacy --dir ~/.claude

# Log in to a profile (launches `claude` with CLAUDE_CONFIG_DIR set;
# log in inside the session, e.g. with /login, then exit).
claudepool login work

# See what you have.
claudepool list

# Point VS Code's Claude Code extension at a profile.
claudepool use work

# Check what's currently active.
claudepool status
```

After `claudepool use`, reload VS Code ("Developer: Reload Window") for
the change to take effect. Pass `--reload` to attempt this automatically
(best-effort; see Limitations).

## Auto-failover on rate limit

Claude Code fires a `StopFailure` hook (matcher `rate_limit`) whenever a
turn dies from a 429 — and the hook still runs even though the model
itself can no longer respond, because it's the local Claude Code process
running it, not the rate-limited session. Wire that up to automatically
switch and reload:

```json
{
  "hooks": {
    "StopFailure": [
      {
        "matcher": "rate_limit",
        "hooks": [{ "type": "command", "command": "claudepool failover" }]
      }
    ]
  }
}
```

Add that to your Claude Code `settings.json`. `claudepool failover`
switches VS Code to the next *logged-in* profile other than the one
currently active, and makes a best-effort attempt to reload VS Code —
no manual `claudepool use` + reload shortcut needed.

**What this does not do:** it doesn't carry the conversation over. Each
profile is a fully isolated `CLAUDE_CONFIG_DIR`, so the account you
fail over to has no record of the chat that just hit its limit — you'll
need to re-ask your question once VS Code reloads. True mid-conversation
continuity would require sharing session history across profiles, which
breaks that isolation and isn't something this tool does.

## What it fixes vs. a naive version

1. **Position-independent settings patch.** Finds the `CLAUDE_CONFIG_DIR`
   entry anywhere in the `claudeCode.environmentVariables` array (not just
   as the first element), in either key order, and creates the setting
   from scratch if it's missing entirely.
2. **Optional auto-reload.** `--reload` makes a best-effort attempt
   (`xdotool`/`wmctrl` on Linux, AppleScript on macOS) to trigger
   "Developer: Reload Window" for you. Default behavior is unchanged:
   print the manual instruction, since GUI automation is inherently
   fragile and not available everywhere (and does nothing on Windows).
3. **Backup rotation.** Each `use` still backs up `settings.json` first,
   but only the last `--keep` (default 5) backups are retained.
4. **Cross-platform settings path.** Auto-detects
   `settings.json` for VS Code and VS Code Insiders on Linux, macOS, and
   Windows; override with `--settings /path/to/settings.json`.
5. **Credential check.** `use` refuses to switch to a profile that has no
   `.credentials.json` yet (i.e. you haven't logged in), unless you pass
   `--force`. `list` flags logged-in vs. not.

## Limitations

- Still requires a VS Code window reload after switching, unless you use
  `--reload` (best-effort, and does nothing on Windows).
- Only manages the VS Code extension's setting; it doesn't change which
  account a terminal `claude` session uses (use
  `CLAUDE_CONFIG_DIR=<dir> claude` directly, or `claudepool login <name>`,
  for that).
- `CLAUDE_CONFIG_DIR` is not an officially documented Anthropic setting;
  behavior could change in a future Claude Code release.
