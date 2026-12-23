"""Configuration schema, v1->v2 migration, atomic I/O, and Windows autostart helpers."""

from __future__ import annotations

import contextlib
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

APP_NAME = "Prompt Enhancer"
BASE_DIR = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    """Return True when running from a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False))


def resolve_config_path() -> Path:
    """Return the active configuration file path.

    In frozen mode, a ``config.json`` next to the executable activates portable mode;
    otherwise ``%APPDATA%/Prompt Enhancer/config.json`` is used.
    """
    if is_frozen():
        portable = Path(sys.executable).resolve().parent / "config.json"
        if portable.exists():
            return portable
        appdata = os.environ.get("APPDATA", "") or str(Path.home())
        return Path(appdata) / APP_NAME / "config.json"
    return BASE_DIR / "config.json"


CONFIG_PATH = resolve_config_path()

ENV_API_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 2,
    "active_provider": "gemini",
    "hotkey": "ctrl+alt+e",
    "reply_language": "auto",
    "prompt_mode": "auto",
    "preserve_clipboard": True,
    "secret_guard": True,
    "allow_insecure_http": False,
    "trust_localhost": True,
    "temperature": 0.3,
    "timeout_sec": 20,
    "retries_per_model": 2,
    "theme": "dark",
    "providers": {
        "gemini": {
            "api_key": "",
            "model": "gemini-flash-lite-latest",
            "fallback_models": [
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
                "gemini-flash-latest",
            ],
        },
        "openai": {
            "api_key": "",
            "model": "gpt-4o-mini",
            "fallback_models": [],
        },
        "anthropic": {
            "api_key": "",
            "model": "claude-haiku-4-5",
            "fallback_models": [],
        },
        "openai_compatible": {
            "base_url": "http://localhost:11434/v1",
            "api_key": "",
            "model": "qwen2.5:7b",
            "fallback_models": [],
        },
    },
}


def default_config() -> dict[str, Any]:
    """Return a deep copy of the default v2 configuration."""
    return copy.deepcopy(DEFAULT_CONFIG)


def _clamp_number(value: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, num))


def _clamp_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Clamp numeric configuration values to safe operational bounds."""
    cfg["temperature"] = _clamp_number(cfg.get("temperature"), 0.0, 2.0, 0.3)
    cfg["timeout_sec"] = int(_clamp_number(cfg.get("timeout_sec"), 1, 300, 20))
    cfg["retries_per_model"] = int(_clamp_number(cfg.get("retries_per_model"), 1, 10, 2))
    return cfg


def _migrate_v1_to_v2(raw: dict[str, Any]) -> dict[str, Any]:
    cfg = default_config()
    gem = cfg["providers"]["gemini"]
    if "api_key" in raw:
        gem["api_key"] = str(raw["api_key"] or "")
    if raw.get("model"):
        gem["model"] = str(raw["model"])
    if isinstance(raw.get("fallback_models"), list):
        gem["fallback_models"] = [str(m).strip() for m in raw["fallback_models"] if str(m).strip()]

    for key in (
        "hotkey",
        "reply_language",
        "temperature",
        "timeout_sec",
        "retries_per_model",
        "theme",
    ):
        if key in raw and raw[key] is not None:
            cfg[key] = raw[key]
    return _clamp_settings(cfg)


def _merge_v2(raw: dict[str, Any]) -> dict[str, Any]:
    cfg = default_config()
    for key, val in raw.items():
        if key == "providers" and isinstance(val, dict):
            for pid, pdata in val.items():
                if not isinstance(pdata, dict):
                    continue
                if pid in cfg["providers"]:
                    cfg["providers"][pid].update(pdata)
                else:
                    cfg["providers"][pid] = dict(pdata)
        else:
            cfg[key] = val

    # Ensure fallback_models is always a list of non-empty strings
    for pdata in cfg["providers"].values():
        fb = pdata.get("fallback_models", [])
        if isinstance(fb, str):
            pdata["fallback_models"] = [m.strip() for m in fb.split(",") if m.strip()]
        elif isinstance(fb, list):
            pdata["fallback_models"] = [str(m).strip() for m in fb if str(m).strip()]
        else:
            pdata["fallback_models"] = []

    if cfg.get("active_provider") not in cfg["providers"]:
        cfg["active_provider"] = "gemini"
    if cfg.get("theme") not in ("dark", "light"):
        cfg["theme"] = "dark"
    if cfg.get("prompt_mode") not in ("auto", "coding", "translate", "concise"):
        cfg["prompt_mode"] = "auto"
    cfg["preserve_clipboard"] = bool(cfg.get("preserve_clipboard", True))
    cfg["secret_guard"] = bool(cfg.get("secret_guard", True))
    cfg["allow_insecure_http"] = bool(cfg.get("allow_insecure_http", False))
    cfg["trust_localhost"] = bool(cfg.get("trust_localhost", True))
    return _clamp_settings(cfg)


def _backup_corrupt_config(target: Path) -> None:
    backup = target.with_suffix(target.suffix + ".bak")
    with contextlib.suppress(OSError):
        shutil.copy2(target, backup)


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    """Load configuration, migrating v1 files and recovering from corrupt JSON."""
    target = Path(path) if path is not None else resolve_config_path()
    if not target.exists():
        cfg = default_config()
        save_config(cfg, target)
        return cfg

    try:
        with target.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (json.JSONDecodeError, OSError):
        _backup_corrupt_config(target)
        cfg = default_config()
        save_config(cfg, target)
        return cfg

    if not isinstance(raw, dict):
        _backup_corrupt_config(target)
        cfg = default_config()
        save_config(cfg, target)
        return cfg

    if "providers" not in raw:
        cfg = _migrate_v1_to_v2(raw)
        save_config(cfg, target)
        return cfg

    return _merge_v2(raw)


def save_config(cfg: dict[str, Any], path: Path | str | None = None) -> None:
    """Atomically write configuration as UTF-8 JSON (temp file + ``os.replace``)."""
    target = Path(path) if path is not None else resolve_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    to_save = _clamp_settings(copy.deepcopy(cfg))
    to_save["version"] = 2

    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".config.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(to_save, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def effective_api_key(cfg: dict[str, Any], provider_id: str) -> str:
    """Return the configured API key for a provider, falling back to its env var."""
    pcfg = cfg.get("providers", {}).get(provider_id, {})
    key = str(pcfg.get("api_key", "") or "").strip()
    if key:
        return key
    env_name = ENV_API_KEYS.get(provider_id)
    if env_name:
        return os.environ.get(env_name, "").strip()
    return ""


# ---------------------------------------------------------------------------
# Windows Startup shortcut helpers (no pywin32 required)
# ---------------------------------------------------------------------------
def startup_shortcut_path() -> Path:
    """Return the path to the Windows Startup shortcut for Prompt Enhancer."""
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return (
            Path.home()
            / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup"
            / f"{APP_NAME}.lnk"
        )
    return Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup" / f"{APP_NAME}.lnk"


def is_autostart_enabled() -> bool:
    """Return True if the Windows Startup shortcut currently exists."""
    if sys.platform != "win32":
        return False
    return startup_shortcut_path().exists()


def _ps_escape(value: str) -> str:
    return value.replace("'", "''")


def set_autostart(enabled: bool) -> None:
    """Create or remove the Windows Startup shortcut (no-op on non-Windows platforms)."""
    if sys.platform != "win32":
        return
    lnk = startup_shortcut_path()
    if not enabled:
        if lnk.exists():
            lnk.unlink()
        return

    lnk.parent.mkdir(parents=True, exist_ok=True)
    if is_frozen():
        exe = Path(sys.executable).resolve()
        target = str(exe)
        args = "--minimized"
        workdir = str(exe.parent)
        icon_loc = f"{target},0"
    else:
        pythonw = shutil.which("pythonw") or sys.executable
        if pythonw.lower().endswith("python.exe"):
            candidate = Path(pythonw).with_name("pythonw.exe")
            if candidate.exists():
                pythonw = str(candidate)
        target = pythonw
        script = str(BASE_DIR / "app.pyw")
        args = f'"{script}" --minimized'
        workdir = str(BASE_DIR)
        ico = BASE_DIR / "assets" / "icon.ico"
        icon_loc = str(ico) if ico.exists() else ""

    icon_line = f"$s.IconLocation = '{_ps_escape(icon_loc)}'; " if icon_loc else ""
    ps_cmd = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{_ps_escape(str(lnk))}'); "
        f"$s.TargetPath = '{_ps_escape(target)}'; "
        f"$s.Arguments = '{_ps_escape(args)}'; "
        f"$s.WorkingDirectory = '{_ps_escape(workdir)}'; "
        f"$s.Description = '{APP_NAME}'; "
        f"{icon_line}"
        "$s.Save()"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
        check=True,
        creationflags=flags,
    )
