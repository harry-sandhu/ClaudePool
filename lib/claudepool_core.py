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
CRED_FILENAME = ".credentials.json"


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
    """Returns [(name, dir, logged_in_bool), ...]."""
    store = load_store()
    out = []
    for name, info in store["profiles"].items():
        d = info["dir"]
        out.append((name, d, has_credentials(d)))
    return out


def add_profile(name, explicit_dir=None, force=False):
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
    return config_dir


def remove_profile(name):
    store = load_store()
    if name not in store["profiles"]:
        raise ClaudepoolError(f"No such profile: {name}")
    del store["profiles"][name]
    save_store(store)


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
    return env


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


NAME_FIRST = re.compile(
    r'("name"\s*:\s*"CLAUDE_CONFIG_DIR"\s*,\s*"value"\s*:\s*")[^"]*(")'
)
VALUE_FIRST = re.compile(
    r'("value"\s*:\s*")[^"]*("\s*,\s*"name"\s*:\s*"CLAUDE_CONFIG_DIR")'
)
ENV_ARRAY = re.compile(r'"claudeCode\.environmentVariables"\s*:\s*\[')


def rotate_backups(settings_path: Path, keep: int):
    pattern = settings_path.name + ".bak-*"
    backups = sorted(settings_path.parent.glob(pattern))
    excess = len(backups) - keep
    for old in backups[:max(excess, 0)]:
        old.unlink()


def patch_settings(text: str, config_dir: str):
    """Returns (new_text, mode) where mode describes what was done."""
    matches = list(NAME_FIRST.finditer(text)) + list(VALUE_FIRST.finditer(text))
    if len(matches) > 1:
        raise ClaudepoolError(
            "Found more than one CLAUDE_CONFIG_DIR entry in settings.json; "
            "resolve the duplicate by hand before switching."
        )
    if len(matches) == 1:
        m = matches[0]
        new_text = text[: m.start()] + m.group(1) + config_dir + m.group(2) + text[m.end():]
        return new_text, "updated existing entry"

    m = ENV_ARRAY.search(text)
    if m:
        insert = f'{{"name": "CLAUDE_CONFIG_DIR", "value": "{config_dir}"}}, '
        new_text = text[: m.end()] + insert + text[m.end():]
        return new_text, "added entry to existing claudeCode.environmentVariables array"

    brace = text.find("{")
    if brace == -1:
        raise ClaudepoolError("settings.json does not look like a JSON object; refusing to edit.")
    insert = (
        f'\n  "claudeCode.environmentVariables": '
        f'[{{"name": "CLAUDE_CONFIG_DIR", "value": "{config_dir}"}}],'
    )
    new_text = text[: brace + 1] + insert + text[brace + 1:]
    return new_text, "created claudeCode.environmentVariables setting"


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
    new_text, mode = patch_settings(text, config_dir)

    backup = settings_path.with_name(
        settings_path.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
    )
    shutil.copy2(settings_path, backup)
    settings_path.write_text(new_text)
    rotate_backups(settings_path, keep)

    return {
        "settings_path": settings_path,
        "mode": mode,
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
