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

## Sharing config across profiles

Profiles are fully isolated by default, which means setting each one up
from scratch. To share `CLAUDE.md`, `skills/`, and `plugins/` across
accounts instead of duplicating them:

```bash
claudepool share work
claudepool share personal
```

The first profile you share *donates* its existing copy to become the
canonical one, under `~/.claudepool/shared/`; every profile you share
after that gets its own copy moved aside as `<item>.pre-share-backup`
(never deleted) and replaced with a symlink to the shared copy. Credentials
(`.credentials.json`) are never shared — only what you ask for, via `--items`.

## Sharing one project's conversation (not all of them)

`--items projects` would share Claude Code's *entire* session directory —
every project, visible to every profile. Usually you don't want that:
you want *this* project's conversation kept in sync across accounts,
without also exposing every other project you've ever worked on.

```bash
claudepool share-project work
claudepool share-project personal
```

Run from inside the project (or pass a path). It shares only that one
project's transcript folder — identified the same way Claude Code names
it (`/home/you/projects/foo` → `-home-you-projects-foo`) — between
whichever profiles you run it for. A second project you haven't shared
stays completely invisible to the other profile; nothing else leaks.

Check what's currently shared vs. isolated for a profile, read-only:

```bash
claudepool sharing work
```

Lists every config item (`CLAUDE.md`, `skills`, `plugins`) and every
project under that profile, each marked `[shared]` or `[isolated]`.

## Usage/quota visibility

Claude Code's *statusline* feature (different from the chat) receives
live `rate_limits.five_hour` / `seven_day` usage percentages for
Pro/Max/Ultra accounts. Point a profile's statusline at claudepool's
collector to surface that in `claudepool list` and the GUI:

```bash
claudepool track work
```

This sets `work`'s own `settings.json` (not VS Code's) to run
`claudepool-statusline`, which both prints a normal status line and
caches the usage percentages to `claudepool-usage.json` inside that
profile's directory. `claudepool list` then shows e.g. `5h 42% 7d 18%`
next to that account. It refuses to overwrite a statusline you've
already customized for that profile. Usage only appears after Claude
Code has actually run in that profile at least once, and only for
Pro/Max/Ultra accounts.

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

**On conversation continuity:** by default, profiles are fully isolated,
so a fresh profile has no record of the chat that just hit its limit.
But the chat transcript itself lives in `CLAUDE_CONFIG_DIR/projects/`,
not anywhere tied to the account's identity — so if you share *this*
project between profiles first (`claudepool share-project work` and
`claudepool share-project personal`, run from the project directory),
failover *does* carry the conversation over: the next account reads
the same transcript for that project, the same way two config dirs
with that one project's folder symlinked to each other always have.
Other projects you haven't shared stay untouched — see "Sharing one
project's conversation" above.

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
6. **macOS Keychain isolation.** On macOS, `use`/`failover`/`login` also set
   `CLAUDE_SECURESTORAGE_CONFIG_DIR` alongside `CLAUDE_CONFIG_DIR`, so each
   profile's Keychain entries stay separate too (Claude Code 2.1.144+).
   No effect on Linux/Windows.

## Limitations

- Still requires a VS Code window reload after switching, unless you use
  `--reload` (best-effort, and does nothing on Windows).
- Only manages the VS Code extension's setting; it doesn't change which
  account a terminal `claude` session uses (use
  `CLAUDE_CONFIG_DIR=<dir> claude` directly, or `claudepool login <name>`,
  for that).
- `CLAUDE_CONFIG_DIR` is not an officially documented Anthropic setting;
  behavior could change in a future Claude Code release.
