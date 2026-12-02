# ClaudePool

*by DevinDespair*

[![Star on GitHub](https://img.shields.io/github/stars/harry-sandhu/ClaudePool?style=social)](https://github.com/harry-sandhu/ClaudePool)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Switch the **VS Code Claude Code extension** between multiple Claude
accounts — e.g. a separate account per client, per project, or for work vs.
personal use — without losing the conversation you were in when you switch.

Plain Python 3, no third-party dependencies, nothing pre-wired in. It never
touches an existing `~/.claude*` directory unless you explicitly register
it as a profile. Each person installs it and logs into their own account(s).

- **CLI + GUI**, same logic underneath either way.
- **Auto-failover**: detects a 429 via Claude Code's own hook, switches to
  the next logged-in account, and reloads VS Code — no manual steps.
- **Conversations follow you**: profiles share `projects/` by default, so
  switching accounts mid-task doesn't start you over.
- **Finds accounts you already have** (`~/.claude`, `~/.claude-work`, …)
  so you never lose track of one once you start adding profiles.
- **Usage/quota visibility** in `claudepool list` via Claude Code's own
  statusline data.
- Cross-platform (Linux/macOS/Windows), with macOS Keychain isolation
  per profile.

## Install

```bash
git clone https://github.com/harry-sandhu/ClaudePool.git
cd ClaudePool
./install.sh
```

This copies the files to `~/.local/share/claudepool` and adds two launcher
commands to `~/.local/bin`: `claudepool` (CLI) and `claudepool-gui` (GUI).
Make sure `~/.local/bin` is on your `PATH`.

The GUI needs Tkinter's system package: `tk` on Arch, `python3-tk` on
Debian/Ubuntu, bundled already with macOS/Windows Python installers.

## Quickstart

```bash
claudepool add work        # register a new profile
claudepool login work      # launch `claude`, log in (e.g. /login), exit
claudepool use work        # point VS Code's Claude Code extension at it
```

Reload VS Code ("Developer: Reload Window") for the switch to take effect,
or pass `--reload` to `use` for a best-effort automatic reload.

Already have an existing account claudepool doesn't know about yet?

```bash
claudepool detect          # read-only: lists it
claudepool detect --import # registers it, untouched
```

## GUI

```bash
claudepool-gui
```

A small window listing your accounts, with usage percentages where
available. **+ Add Account** prompts for a name and creates the profile,
then offers to open a terminal running `claude` so you can log in right
away. Select an account for **Login**, **Use in VS Code**, or **Remove**.

On launch it silently checks for unregistered accounts (see "Finding
accounts you already have" below) and offers to import any it finds; the
**Detect Accounts** toolbar button re-runs that check on demand.

The GUI is a thin front end over the CLI below — nothing it does isn't
also a `claudepool` subcommand.

## CLI reference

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

# See what you have, including usage % if tracked (see below).
claudepool list

# Point VS Code's Claude Code extension at a profile.
claudepool use work [--reload] [--force]

# Check what's currently active.
claudepool status

# Forget a profile (its files are left on disk).
claudepool remove work
```

## Finding accounts you already have

If you already log in to Claude Code without claudepool — the default
`~/.claude`, or a second account you've pointed at `~/.claude-work` or
similar via `CLAUDE_CONFIG_DIR` — claudepool won't know about it until you
register it.

```bash
claudepool detect           # read-only: lists any ~/.claude / ~/.claude-*
                             # dir with real credentials that isn't registered
claudepool detect --import  # registers all of them, auto-naming each
                             # (~/.claude -> "default", ~/.claude-work -> "work")
```

Importing only registers the directory as a profile — it never moves,
modifies, or shares anything, and (unlike `add`) does **not** turn on
`projects/` sharing by default, since an imported account already has its
own real history you didn't ask to merge with anything else. Run
`claudepool share <name>` or `share-project` afterwards if you do want
that.

## Conversations: shared by default

`claudepool add` shares every new profile's `projects/` directory with
every other profile automatically — the same arrangement as two real
Claude Code accounts where one's `projects/` is symlinked to the other's:
whichever account you're logged into, you see the same conversation
history for whatever project you're in. This does **not** mix different
projects together — each project is already its own subfolder, named from
its own path, regardless of sharing. Sharing the directory just means
every profile is looking at the same set of subfolders; two different
projects still never share a conversation with each other.

```bash
claudepool add personal                  # shares projects/ with other profiles (default)
claudepool add work --no-share-projects  # this one's conversations stay private to it
```

If you'd rather start isolated and opt specific projects in one at a time
instead, use `--no-share-projects` on every `add`, then:

```bash
claudepool share-project work
claudepool share-project personal
```

Run from inside the project (or pass a path). It shares only that one
project's transcript folder — identified the same way Claude Code names it
(`/home/you/projects/foo` → `-home-you-projects-foo`) — between whichever
profiles you run it for, without sharing the rest of `projects/`.

Check what's currently shared vs. isolated for a profile, read-only:

```bash
claudepool sharing work
```

Lists every config item (`CLAUDE.md`, `skills`, `plugins`) and every
project under that profile, each marked `[shared]` or `[isolated]`.

## Sharing config across profiles

`CLAUDE.md`, `skills/`, and `plugins/` stay private to each profile by
default (unlike `projects/` — see above), which means setting each one up
from scratch. To share them across accounts instead of duplicating:

```bash
claudepool share work
claudepool share personal
```

The first profile you share *donates* its existing copy to become the
canonical one, under `~/.claudepool/shared/`; every profile you share after
that gets its own copy moved aside as `<item>.pre-share-backup` (never
deleted) and replaced with a symlink to the shared copy. Credentials
(`.credentials.json`) are never shared — only what you ask for, via
`--items`.

## Usage/quota visibility

Claude Code's *statusline* feature (different from the chat) receives live
`rate_limits.five_hour` / `seven_day` usage percentages for Pro/Max/Ultra
accounts. Point a profile's statusline at claudepool's collector to surface
that in `claudepool list` and the GUI:

```bash
claudepool track work
```

This sets `work`'s own `settings.json` (not VS Code's) to run
`claudepool-statusline`, which both prints a normal status line and caches
the usage percentages to `claudepool-usage.json` inside that profile's
directory. `claudepool list` then shows e.g. `5h 42% 7d 18%` next to that
account. It refuses to overwrite a statusline you've already customized
for that profile. Usage only appears after Claude Code has actually run in
that profile at least once, and only for Pro/Max/Ultra accounts.

## Auto-failover on rate limit

Claude Code fires a `StopFailure` hook (matcher `rate_limit`) whenever a
turn dies from a 429 — and the hook still runs even though the model itself
can no longer respond, because it's the local Claude Code process running
it, not the rate-limited session. Wire that up to automatically switch and
reload:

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
currently active, and makes a best-effort attempt to reload VS Code — no
manual `claudepool use` + reload needed.

**On conversation continuity:** since profiles share `projects/` by
default (see "Conversations: shared by default" above), failover *does*
carry the conversation over — the account you land on reads the same
transcript for whatever project you're in, because that directory was
never actually separated between them. If you added a profile with
`--no-share-projects`, failing over to it starts blank instead.

**A note on account policy:** Anthropic's consumer terms are reported to
treat rotating between accounts specifically *to get around* usage limits
as against the rules, separately from simply holding multiple accounts
for separate legitimate uses (work vs. personal, different clients, etc.).
This tool doesn't touch OAuth tokens or route them through anything other
than the official `claude` CLI — each profile just logs in normally — but
the account-policy question is between you and Anthropic's terms, not
something this README can settle. Use your own judgment.

## Prior art / why this one

Several community tools already do something similar via the
(undocumented) `CLAUDE_CONFIG_DIR` environment variable: `claude-switch`,
`ccswap`, `claude-account-switch`, `mcc`, `ccprofile`, `claudewho`, and
others. Compared to a naive version of the same idea, this one:

1. **Patches settings position-independently.** Finds the
   `CLAUDE_CONFIG_DIR` entry anywhere in the `claudeCode.environmentVariables`
   array (not just as the first element), in either key order, and creates
   the setting from scratch if it's missing entirely.
2. **Offers optional auto-reload.** `--reload` makes a best-effort attempt
   (`xdotool`/`wmctrl` on Linux, AppleScript on macOS) to trigger
   "Developer: Reload Window" for you. Default behavior is unchanged: print
   the manual instruction, since GUI automation is inherently fragile and
   not available everywhere (and does nothing on Windows).
3. **Rotates backups.** Each `use` still backs up `settings.json` first,
   but only the last `--keep` (default 5) backups are retained.
4. **Finds settings.json cross-platform.** Auto-detects it for VS Code and
   VS Code Insiders on Linux, macOS, and Windows; override with
   `--settings /path/to/settings.json`.
5. **Checks credentials first.** `use` refuses to switch to a profile that
   has no `.credentials.json` yet (i.e. you haven't logged in), unless you
   pass `--force`. `list` flags logged-in vs. not.
6. **Isolates macOS Keychain entries.** On macOS, `use`/`failover`/`login`
   also set `CLAUDE_SECURESTORAGE_CONFIG_DIR` alongside
   `CLAUDE_CONFIG_DIR`, so each profile's Keychain entries stay separate too
   (Claude Code 2.1.144+). No effect on Linux/Windows.
7. **Shares conversations across accounts by default**, and finds accounts
   you already have — see the two sections above.

## Limitations

- Still requires a VS Code window reload after switching, unless you use
  `--reload` (best-effort, and does nothing on Windows).
- Only manages the VS Code extension's setting; it doesn't change which
  account a terminal `claude` session uses (use
  `CLAUDE_CONFIG_DIR=<dir> claude` directly, or `claudepool login <name>`,
  for that).
- `CLAUDE_CONFIG_DIR` is not an officially documented Anthropic setting;
  behavior could change in a future Claude Code release.

## License

[MIT](LICENSE)
