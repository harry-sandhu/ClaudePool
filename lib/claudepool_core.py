"""Shared logic for claudepool's CLI and GUI.

Manages named profiles (each a CLAUDE_CONFIG_DIR) and patches VS Code's
claudeCode.environmentVariables setting to switch which Claude account
the Claude Code extension uses. Nothing here touches an existing Claude
config directory unless it is explicitly registered as a profile.

Every public function raises ClaudepoolError on failure instead of
exiting the process, so both the CLI and the GUI can present errors
their own way.
"""
import json
import os
import platform
import re
import shutil
import time
from pathlib import Path

STORE_DIR = Path(os.environ.get("CLAUDEPOOL_HOME", Path.home() / ".config" / "claudepool"))
STORE_FILE = STORE_DIR / "profiles.json"
PROFILES_DIR = Path.home() / ".claudepool" / "profiles"
SHARED_DIR = Path.home() / ".claudepool" / "shared"
CRED_FILENAME = ".credentials.json"
SHARE_ITEMS = ("CLAUDE.md", "skills", "plugins")


class ClaudepoolError(Exception):
    pass


# ---- profile store --------------------------------------------------------

def load_store():
    if not STORE_FILE.is_file():
        return {"profiles": {}}
    return json.loads(STORE_FILE.read_text())


def save_store(store):
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STORE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, indent=2) + "\n")
    tmp.replace(STORE_FILE)


def has_credentials(config_dir) -> bool:
    f = Path(config_dir) / CRED_FILENAME
    return f.is_file() and f.stat().st_size > 0


def list_profiles():
    """Returns [(name, dir, logged_in_bool, usage_dict_or_None), ...].

    usage_dict (when present) looks like {"five_hour": 42, "seven_day": 18}
    (percentages), populated only if `claudepool track <name>` has been run
    and Claude Code has invoked the statusline at least once.
    """
    store = load_store()
    out = []
    for name, info in store["profiles"].items():
        d = info["dir"]
        out.append((name, d, has_credentials(d), read_usage_cache(d)))
    return out


def read_usage_cache(config_dir):
    f = Path(config_dir) / "claudepool-usage.json"
    if not f.is_file():
        return None
    try:
        return json.loads(f.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def add_profile(name, explicit_dir=None, force=False, share_projects=True):
    """share_projects=True (the default) symlinks this profile's whole
    projects/ directory into the shared store, same as a fresh install of
    a second Claude Code account whose projects/ you point at an existing
    one: every account sees every project's conversation history, but
    projects stay separate from each other regardless, since Claude Code
    already keys each one by its own path. Pass False to keep this
    profile's conversations private to itself.
    """
    store = load_store()
    if name in store["profiles"] and not force:
        raise ClaudepoolError(f"Profile '{name}' already exists. Use --force to overwrite.")

    if explicit_dir:
        config_dir = Path(explicit_dir).expanduser().resolve()
    else:
        config_dir = PROFILES_DIR / name

    config_dir.mkdir(parents=True, exist_ok=True)
    store["profiles"][name] = {"dir": str(config_dir)}
    save_store(store)

    if share_projects:
        enable_sharing(name, items=["projects"])

    return config_dir


def remove_profile(name):
    store = load_store()
    if name not in store["profiles"]:
        raise ClaudepoolError(f"No such profile: {name}")
    del store["profiles"][name]
    save_store(store)


def detect_unregistered_accounts():
    """Finds real Claude config directories on this machine that aren't
    registered as claudepool profiles yet: the default ~/.claude, and any
    ~/.claude-* sibling that looks like an actual account (has
    .credentials.json or .claude.json), skipping claudepool's own
    ~/.claudepool/profiles/* directories.
    """
    store = load_store()
    registered = set()
    for info in store["profiles"].values():
        try:
            registered.add(str(Path(info["dir"]).resolve()))
        except OSError:
            pass

    managed_root = None
    if PROFILES_DIR.exists():
        managed_root = str(PROFILES_DIR.resolve())

    home = Path.home()
    seen = set()
    candidates = []

    def consider(d: Path):
        if not d.is_dir() or d.is_symlink():
            return
        try:
            resolved = str(d.resolve())
        except OSError:
            return
        if resolved in seen or resolved in registered:
            return
        if managed_root and resolved.startswith(managed_root):
            return
        if not ((d / CRED_FILENAME).is_file() or (d / ".claude.json").is_file()):
            return
        seen.add(resolved)
        candidates.append(d)

    consider(home / ".claude")
    for entry in sorted(home.glob(".claude-*")):
        consider(entry)

    return candidates


def suggest_profile_name(path: Path, existing_names):
    name = path.name
    if name == ".claude":
        base = "default"
    else:
        base = name.lstrip(".").replace("claude-", "", 1)
        if base in ("", "claude"):
            base = "imported"
    candidate = base
    i = 2
    while candidate in existing_names:
        candidate = f"{base}{i}"
        i += 1
    return candidate


def import_account(path, name=None):
    """Registers an existing Claude config directory as a profile,
    auto-naming it if `name` isn't given. Returns (config_dir, name).

    Unlike `add_profile`'s own default, this never turns on projects/
    sharing: an imported account already has its own real conversation
    history, and enabling sharing would move that directory aside as a
    backup and replace it with a symlink. Importing should only ever
    register what's already there, never touch it. Use `claudepool share`
    /`share-project` afterwards if sharing is actually wanted.
    """
    store = load_store()
    if not name:
        name = suggest_profile_name(Path(path), set(store["profiles"].keys()))
    config_dir = add_profile(name, explicit_dir=str(path), share_projects=False)
    return config_dir, name


def get_profile_dir(name):
    store = load_store()
    info = store["profiles"].get(name)
    if not info:
        raise ClaudepoolError(f"No such profile: {name}. Add it first with: claudepool add {name}")
    return info["dir"]


def login_env(name):
    """Returns an environment dict with CLAUDE_CONFIG_DIR set for this profile."""
    config_dir = get_profile_dir(name)
    env = os.environ.copy()
    env["CLAUDE_CONFIG_DIR"] = config_dir
    if platform.system() == "Darwin":
        # Keeps each profile's OAuth/Keychain entries separate too, matching
        # Claude Code 2.1.144+'s config-dir-scoped Keychain support.
        env["CLAUDE_SECURESTORAGE_CONFIG_DIR"] = config_dir
    return env


def enable_sharing(name, items=None):
    """Symlinks CLAUDE.md/skills/plugins (by default) from a shared directory
    into this profile, so multiple accounts don't need duplicate setup.

    The first profile to share an item "donates" its existing copy to
    become the canonical shared one; later profiles' own copies are moved
    aside as `<item>.pre-share-backup` rather than deleted.
    """
    items = list(items) if items else list(SHARE_ITEMS)
    profile_dir = Path(get_profile_dir(name))
    SHARED_DIR.mkdir(parents=True, exist_ok=True)

    shared = []
    for item in items:
        target = SHARED_DIR / item
        source = profile_dir / item
        source.parent.mkdir(parents=True, exist_ok=True)
        target.parent.mkdir(parents=True, exist_ok=True)

        if source.is_symlink():
            shared.append(item)
            continue

        if source.exists():
            if not target.exists():
                shutil.move(str(source), str(target))
            else:
                backup = source.parent / (source.name + ".pre-share-backup")
                if backup.exists():
                    if backup.is_dir():
                        shutil.rmtree(backup)
                    else:
                        backup.unlink()
                shutil.move(str(source), str(backup))

        if not target.exists():
            if target.suffix:
                target.touch()
            else:
                target.mkdir(parents=True, exist_ok=True)

        source.symlink_to(target, target_is_directory=target.is_dir())
        shared.append(item)

    return {"shared_dir": SHARED_DIR, "items": shared}


def project_slug(path=None):
    """Claude Code's naming for a project's folder under projects/: the
    absolute path with path separators replaced by '-'."""
    p = str(Path(path or os.getcwd()).resolve())
    slug = p.replace(os.sep, "-")
    if os.altsep:
        slug = slug.replace(os.altsep, "-")
    return slug


def share_project(name, path=None):
    """Shares just one project's conversation history between profiles,
    instead of the whole projects/ directory (which would expose every
    project to every profile). Call once per profile you want in sync.
    """
    slug = project_slug(path)
    result = enable_sharing(name, items=[f"projects/{slug}"])
    result["project_path"] = str(Path(path or os.getcwd()).resolve())
    result["slug"] = slug
    return result


def sharing_status(name):
    """Read-only view: what's shared vs. isolated for a profile.

    Returns {"shared_dir": ..., "items": [(item, shared_bool), ...],
    "projects": [(slug, shared_bool), ...]}.
    """
    profile_dir = Path(get_profile_dir(name))

    items = []
    for item in SHARE_ITEMS:
        source = profile_dir / item
        items.append((item, source.is_symlink()))

    projects = []
    projects_dir = profile_dir / "projects"
    if projects_dir.is_dir():
        for entry in sorted(projects_dir.iterdir()):
            projects.append((entry.name, entry.is_symlink()))

    return {"shared_dir": SHARED_DIR, "items": items, "projects": projects}


STATUSLINE_SCRIPT_NAME = "claudepool-statusline"


def _find_statusline_script():
    found = shutil.which(STATUSLINE_SCRIPT_NAME)
    if found:
        return found
    local = Path.home() / ".local" / "share" / "claudepool" / "bin" / STATUSLINE_SCRIPT_NAME
    if local.is_file():
        return str(local)
    repo_copy = Path(__file__).resolve().parent.parent / "bin" / STATUSLINE_SCRIPT_NAME
    if repo_copy.is_file():
        return str(repo_copy)
    raise ClaudepoolError(
        f"Could not find {STATUSLINE_SCRIPT_NAME} on PATH or in the usual install locations. "
        "Reinstall claudepool (./install.sh) first."
    )


def enable_usage_tracking(name):
    """Points a profile's own settings.json at claudepool-statusline, so
    Claude Code's rate-limit usage gets cached for claudepool to read.
    Only Pro/Max/Ultra accounts get rate_limits data from Claude Code;
    on other accounts the statusline still runs but usage stays empty.
    """
    profile_dir = Path(get_profile_dir(name))
    script = _find_statusline_script()
    settings_file = profile_dir / "settings.json"

    data = {}
    if settings_file.is_file():
        raw = settings_file.read_text().strip()
        if raw:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                raise ClaudepoolError(
                    f"{settings_file} is not valid JSON; fix or remove it "
                    "before enabling usage tracking."
                )

    existing = data.get("statusLine")
    if existing and existing.get("command") and STATUSLINE_SCRIPT_NAME not in existing["command"]:
        raise ClaudepoolError(
            f"Profile '{name}' already has a custom statusLine command "
            f"({existing['command']!r}); not overwriting it. Remove it from "
            f"{settings_file} first if you want claudepool to manage it."
        )

    data["statusLine"] = {"type": "command", "command": script}
    settings_file.write_text(json.dumps(data, indent=2) + "\n")
    return script


# ---- VS Code settings.json patching ---------------------------------------

def default_settings_candidates():
    system = platform.system()
    home = Path.home()
    candidates = []
    if system == "Darwin":
        base = home / "Library" / "Application Support"
        for name in ("Code", "Code - Insiders"):
            candidates.append(base / name / "User" / "settings.json")
    elif system == "Windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            for name in ("Code", "Code - Insiders"):
                candidates.append(Path(appdata) / name / "User" / "settings.json")
    else:
        base = home / ".config"
        for name in ("Code", "Code - Insiders"):
            candidates.append(base / name / "User" / "settings.json")
    return candidates


def resolve_settings_path(explicit=None):
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise ClaudepoolError(f"Settings file not found: {p}")
        return p
    for p in default_settings_candidates():
        if p.is_file():
            return p
    raise ClaudepoolError(
        "Could not find a VS Code settings.json automatically. "
        "Pass an explicit settings path."
    )


ENV_ARRAY = re.compile(r'"claudeCode\.environmentVariables"\s*:\s*\[')


def _var_patterns(var_name: str):
    name_first = re.compile(rf'("name"\s*:\s*"{var_name}"\s*,\s*"value"\s*:\s*")[^"]*(")')
    value_first = re.compile(rf'("value"\s*:\s*")[^"]*("\s*,\s*"name"\s*:\s*"{var_name}")')
    return name_first, value_first


def managed_vars(config_dir: str):
    """The env vars claudepool manages in VS Code's settings for a profile."""
    v = {"CLAUDE_CONFIG_DIR": config_dir}
    if platform.system() == "Darwin":
        # Keeps each profile's Keychain entries separate too (Claude Code 2.1.144+).
        v["CLAUDE_SECURESTORAGE_CONFIG_DIR"] = config_dir
    return v


# Kept for backwards compatibility / external callers.
NAME_FIRST, VALUE_FIRST = _var_patterns("CLAUDE_CONFIG_DIR")


def rotate_backups(settings_path: Path, keep: int):
    pattern = settings_path.name + ".bak-*"
    backups = sorted(settings_path.parent.glob(pattern))
    excess = len(backups) - keep
    for old in backups[:max(excess, 0)]:
        old.unlink()


def patch_settings_var(text: str, var_name: str, value: str):
    """Returns (new_text, mode) for one managed variable."""
    name_first, value_first = _var_patterns(var_name)
    matches = list(name_first.finditer(text)) + list(value_first.finditer(text))
    if len(matches) > 1:
        raise ClaudepoolError(
            f"Found more than one {var_name} entry in settings.json; "
            "resolve the duplicate by hand before switching."
        )
    if len(matches) == 1:
        m = matches[0]
        new_text = text[: m.start()] + m.group(1) + value + m.group(2) + text[m.end():]
        return new_text, "updated existing entry"

    m = ENV_ARRAY.search(text)
    if m:
        insert = f'{{"name": "{var_name}", "value": "{value}"}}, '
        new_text = text[: m.end()] + insert + text[m.end():]
        return new_text, "added entry to existing claudeCode.environmentVariables array"

    brace = text.find("{")
    if brace == -1:
        raise ClaudepoolError("settings.json does not look like a JSON object; refusing to edit.")
    insert = (
        f'\n  "claudeCode.environmentVariables": '
        f'[{{"name": "{var_name}", "value": "{value}"}}],'
    )
    new_text = text[: brace + 1] + insert + text[brace + 1:]
    return new_text, "created claudeCode.environmentVariables setting"


def patch_settings(text: str, config_dir: str):
    """Back-compat single-variable entry point (CLAUDE_CONFIG_DIR only)."""
    return patch_settings_var(text, "CLAUDE_CONFIG_DIR", config_dir)


def use_profile(name, settings=None, keep=5, force=False):
    """Switches VS Code's settings.json to this profile. Returns a status dict."""
    config_dir = get_profile_dir(name)

    if not has_credentials(config_dir) and not force:
        raise ClaudepoolError(
            f"Profile '{name}' has no {CRED_FILENAME} yet (not logged in). "
            f"Log in first, or pass force=True to switch anyway."
        )

    settings_path = resolve_settings_path(settings)
    text = settings_path.read_text()
    modes = []
    for var_name, value in managed_vars(config_dir).items():
        text, mode = patch_settings_var(text, var_name, value)
        modes.append(f"{var_name}: {mode}")

    backup = settings_path.with_name(
        settings_path.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
    )
    shutil.copy2(settings_path, backup)
    settings_path.write_text(text)
    rotate_backups(settings_path, keep)

    return {
        "settings_path": settings_path,
        "mode": "; ".join(modes),
        "backup": backup,
        "keep": keep,
        "config_dir": config_dir,
    }


def try_auto_reload() -> bool:
    system = platform.system()
    if system == "Darwin":
        script = (
            'tell application "Visual Studio Code" to activate\n'
            'tell application "System Events"\n'
            '  keystroke "p" using {command down, shift down}\n'
            '  delay 0.3\n'
            '  keystroke "Developer: Reload Window"\n'
            '  delay 0.3\n'
            '  key code 36\n'
            'end tell'
        )
        return os.system(f"osascript -e '{script}' >/dev/null 2>&1") == 0
    if system == "Linux":
        if shutil.which("xdotool") and shutil.which("wmctrl"):
            find = os.popen(
                "wmctrl -l | grep -i 'visual studio code' | head -1 | awk '{print $1}'"
            ).read().strip()
            if not find:
                return False
            cmds = [
                f"wmctrl -i -a {find}",
                "sleep 0.3",
                "xdotool key --clearmodifiers ctrl+shift+p",
                "sleep 0.3",
                "xdotool type --clearmodifiers 'Developer: Reload Window'",
                "sleep 0.3",
                "xdotool key --clearmodifiers Return",
            ]
            return os.system(" && ".join(cmds)) == 0
        return False
    return False


def pick_failover_profile(exclude_name=None):
    """Returns the name of the first other logged-in profile, in stored order."""
    store = load_store()
    for name, info in store["profiles"].items():
        if name == exclude_name:
            continue
        if has_credentials(info["dir"]):
            return name
    return None


def failover(settings=None, keep=5):
    """Switches VS Code to the next logged-in profile other than the current one.

    Meant to be run unattended (e.g. from a Claude Code StopFailure hook on
    rate_limit), so it always attempts the best-effort reload.
    """
    status = current_status(settings)
    candidate = pick_failover_profile(exclude_name=status["active_profile"])
    if not candidate:
        raise ClaudepoolError(
            "No other logged-in profile to fail over to. "
            "Add and log in to a second account with: claudepool add <name> && claudepool login <name>"
        )
    result = use_profile(candidate, settings=settings, keep=keep, force=False)
    result["profile"] = candidate
    result["reloaded"] = try_auto_reload()
    return result


def current_status(settings=None):
    settings_path = resolve_settings_path(settings)
    text = settings_path.read_text()
    matches = list(NAME_FIRST.finditer(text)) + list(VALUE_FIRST.finditer(text))
    if not matches:
        return {"settings_path": settings_path, "current_dir": None, "active_profile": None}

    m = matches[0]
    full = m.group(0)
    value_match = re.search(r'"value"\s*:\s*"([^"]*)"', full)
    current_dir = value_match.group(1) if value_match else None

    store = load_store()
    match_name = None
    for name, info in store["profiles"].items():
        if str(Path(info["dir"])) == current_dir:
            match_name = name
            break

    return {"settings_path": settings_path, "current_dir": current_dir, "active_profile": match_name}
