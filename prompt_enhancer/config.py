"""Configuration schema v3, secure credential migration, atomic I/O, and autostart helpers."""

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

from .credentials import get_credential, is_credential_store_available, set_credential

APP_NAME = "Prompt Enhancer"
BASE_DIR = Path(__file__).resolve().parent.parent

LEGACY_MODE_ALIASES = {
    "auto": "general",
    "coding": "coding_agent",
    "translate": "translate",
    "concise": "concise",
}


def is_frozen() -> bool:
    """Return True when running from a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False))


def resolve_app_dir() -> Path:
    """Return the platform-specific user configuration directory."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "") or str(Path.home())
        return Path(appdata) / APP_NAME
    xdg_config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(xdg_config) / "prompt-enhancer"


def resolve_config_path() -> Path:
    """Return the active configuration file path.

    In frozen mode, a ``config.json`` next to the executable activates portable mode;
    otherwise ``%APPDATA%/Prompt Enhancer/config.json`` (Windows) or
    ``$XDG_CONFIG_HOME/prompt-enhancer/config.json`` (Linux) is used.
    """
    if is_frozen():
        portable = Path(sys.executable).resolve().parent / "config.json"
        if portable.exists():
            return portable
        return resolve_app_dir() / "config.json"
    return BASE_DIR / "config.json"


CONFIG_PATH = resolve_config_path()

ENV_API_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 3,
    "active_provider": "gemini",
    "language": "en",
    "hotkey": "ctrl+alt+e",
    "reply_language": "auto",
    "profile_id": "general",
    "pipeline_mode": "fast",
    "preserve_clipboard": True,
    "secret_guard": True,
    "secret_guard_level": "balanced",
    "trust_localhost_for_secrets": False,
    "allow_insecure_http": False,
    "trust_localhost": True,
    "temperature": 0.3,
    "max_output_tokens": 2048,
    "timeout_sec": 20,
    "retries_per_model": 2,
    "enable_fallback": True,
    "block_expensive_fallback": True,
    "max_cost_per_request_usd": 0.05,
    "daily_budget_usd": 0.0,
    "monthly_budget_usd": 0.0,
    "custom_pricing": {},
    "window_geometry": {},
    "theme": "dark",
    "providers": {
        "gemini": {
            "model": "gemini-flash-lite-latest",
            "fallback_models": [
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
                "gemini-flash-latest",
            ],
        },
        "openai": {
            "model": "gpt-4o-mini",
            "fallback_models": [],
        },
        "anthropic": {
            "model": "claude-haiku-4-5",
            "fallback_models": [],
        },
        "openai_compatible": {
            "base_url": "http://localhost:11434/v1",
            "model": "qwen2.5:7b",
            "fallback_models": [],
        },
    },
}


def default_config() -> dict[str, Any]:
    """Return a deep copy of the default v3 configuration (no plaintext keys)."""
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
    cfg["max_output_tokens"] = int(_clamp_number(cfg.get("max_output_tokens"), 128, 16384, 2048))
    cfg["timeout_sec"] = int(_clamp_number(cfg.get("timeout_sec"), 1, 300, 20))
    cfg["retries_per_model"] = int(_clamp_number(cfg.get("retries_per_model"), 1, 10, 2))
    cfg["max_cost_per_request_usd"] = _clamp_number(
        cfg.get("max_cost_per_request_usd"), 0.0, 100.0, 0.05
    )
    cfg["daily_budget_usd"] = _clamp_number(cfg.get("daily_budget_usd"), 0.0, 10000.0, 0.0)
    cfg["monthly_budget_usd"] = _clamp_number(cfg.get("monthly_budget_usd"), 0.0, 100000.0, 0.0)
    return cfg


def _strip_secrets(cfg: dict[str, Any]) -> dict[str, Any]:
    """Remove plaintext ``api_key`` fields and private runtime keys before saving."""
    clean = {k: v for k, v in cfg.items() if not k.startswith("_")}
    providers = clean.get("providers")
    if isinstance(providers, dict):
        for pdata in providers.values():
            if isinstance(pdata, dict):
                pdata.pop("api_key", None)
    return clean


def _migrate_plaintext_key(provider_id: str, key: str, warnings: list[str]) -> bool:
    """Move a plaintext API key into the OS credential store and verify read-back."""
    if not key:
        return True
    if not is_credential_store_available():
        warnings.append(
            f"Could not migrate API key for '{provider_id}' because the OS credential store "
            "is unavailable. Set it via environment variable instead."
        )
        return False
    try:
        set_credential(provider_id, key)
        if get_credential(provider_id) != key:
            warnings.append(
                f"Credential verification failed while migrating API key for '{provider_id}'."
            )
            return False
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Failed to migrate API key for '{provider_id}': {exc}")
        return False
    return True


def _normalize_profile_id(raw_cfg: dict[str, Any]) -> str:
    pid = str(raw_cfg.get("profile_id", "") or "").strip()
    if pid:
        return pid
    legacy = str(raw_cfg.get("prompt_mode", "auto") or "auto").strip()
    return LEGACY_MODE_ALIASES.get(legacy, "general")


def _migrate_v1_to_v3(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str], bool]:
    cfg = default_config()
    warnings: list[str] = []
    migrated_all = True

    gem = cfg["providers"]["gemini"]
    if raw.get("api_key"):
        migrated_all = _migrate_plaintext_key("gemini", str(raw["api_key"]).strip(), warnings)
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
    cfg["profile_id"] = _normalize_profile_id(raw)
    return _clamp_settings(cfg), warnings, migrated_all


def _merge_v2_or_v3(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str], bool, bool]:
    """Merge v2/v3 JSON into defaults. Returns (cfg, warnings, had_plaintext_keys, migrated_all)."""
    cfg = default_config()
    warnings: list[str] = []
    had_plaintext = False
    migrated_all = True

    for key, val in raw.items():
        if key == "providers" and isinstance(val, dict):
            for pid, pdata in val.items():
                if not isinstance(pdata, dict):
                    continue
                cleaned = dict(pdata)
                plain_key = str(cleaned.pop("api_key", "") or "").strip()
                if plain_key:
                    had_plaintext = True
                    ok = _migrate_plaintext_key(pid, plain_key, warnings)
                    if not ok:
                        migrated_all = False
                if pid in cfg["providers"]:
                    cfg["providers"][pid].update(cleaned)
                else:
                    cfg["providers"][pid] = cleaned
        elif key == "prompt_mode":
            if "profile_id" not in raw:
                cfg["profile_id"] = LEGACY_MODE_ALIASES.get(str(val), "general")
        elif not key.startswith("_"):
            cfg[key] = val

    # Normalize fallback_models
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
    if cfg.get("language") not in ("en", "uk"):
        cfg["language"] = "en"
    if cfg.get("pipeline_mode") not in ("fast", "deep"):
        cfg["pipeline_mode"] = "fast"
    if cfg.get("secret_guard_level") not in ("off", "balanced", "strict"):
        cfg["secret_guard_level"] = "balanced"  # noqa: S105
    if not isinstance(cfg.get("custom_pricing"), dict):
        cfg["custom_pricing"] = {}
    if not isinstance(cfg.get("window_geometry"), dict):
        cfg["window_geometry"] = {}

    cfg["profile_id"] = _normalize_profile_id(cfg)
    cfg["preserve_clipboard"] = bool(cfg.get("preserve_clipboard", True))
    cfg["secret_guard"] = bool(cfg.get("secret_guard", True))
    cfg["trust_localhost_for_secrets"] = bool(cfg.get("trust_localhost_for_secrets", False))
    cfg["allow_insecure_http"] = bool(cfg.get("allow_insecure_http", False))
    cfg["trust_localhost"] = bool(cfg.get("trust_localhost", True))
    cfg["enable_fallback"] = bool(cfg.get("enable_fallback", True))
    cfg["block_expensive_fallback"] = bool(cfg.get("block_expensive_fallback", True))
    cfg["version"] = 3

    return _clamp_settings(cfg), warnings, had_plaintext, migrated_all


def _backup_corrupt_config(target: Path) -> None:
    backup = target.with_suffix(target.suffix + ".bak")
    with contextlib.suppress(OSError):
        shutil.copy2(target, backup)


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    """Load configuration, migrating v1/v2 keys into the OS credential store."""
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
        cfg, warnings, migrated_all = _migrate_v1_to_v3(raw)
        if warnings:
            cfg["_migration_warnings"] = warnings
        if migrated_all:
            save_config(cfg, target)
        return cfg

    cfg, warnings, had_plaintext, migrated_all = _merge_v2_or_v3(raw)
    if warnings:
        cfg["_migration_warnings"] = warnings
    if ((had_plaintext and migrated_all) or raw.get("version", 0) < 3) and migrated_all:
        save_config(cfg, target)
    return cfg


def save_config(cfg: dict[str, Any], path: Path | str | None = None) -> None:
    """Atomically write non-sensitive v3 configuration as UTF-8 JSON."""
    target = Path(path) if path is not None else resolve_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    to_save = _clamp_settings(_strip_secrets(copy.deepcopy(cfg)))
    to_save["version"] = 3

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
    """Resolve API key: OS credential store -> environment variable -> in-memory override."""
    with contextlib.suppress(Exception):
        stored = get_credential(provider_id)
        if stored:
            return stored
    env_name = ENV_API_KEYS.get(provider_id)
    if env_name:
        env_val = os.environ.get(env_name, "").strip()
        if env_val:
            return env_val
    pcfg = cfg.get("providers", {}).get(provider_id, {})
    return str(pcfg.get("api_key", "") or "").strip()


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


def linux_autostart_path() -> Path:
    """Return the path to the Freedesktop autostart entry on Linux."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(xdg_config) / "autostart" / "prompt-enhancer.desktop"


def is_autostart_enabled() -> bool:
    """Return True if autostart is currently enabled on the active platform."""
    if sys.platform == "win32":
        return startup_shortcut_path().exists()
    if sys.platform.startswith("linux"):
        return linux_autostart_path().exists()
    return False


def _ps_escape(value: str) -> str:
    return value.replace("'", "''")


def set_autostart(enabled: bool) -> None:
    """Create or remove the OS autostart entry (Windows shortcut or Linux .desktop)."""
    if sys.platform.startswith("linux"):
        desktop = linux_autostart_path()
        if not enabled:
            if desktop.exists():
                desktop.unlink()
            return
        desktop.parent.mkdir(parents=True, exist_ok=True)
        if is_frozen():
            exec_cmd = f'"{Path(sys.executable).resolve()}" --minimized'
        else:
            exec_cmd = f'"{sys.executable}" -m prompt_enhancer --minimized'
        entry = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Version=1.0\n"
            f"Name={APP_NAME}\n"
            "Comment=Turn rough Ukrainian/Russian tasks into structured English prompts\n"
            f"Exec={exec_cmd}\n"
            "Icon=prompt-enhancer\n"
            "Terminal=false\n"
            "Categories=Development;Utility;\n"
            "X-GNOME-Autostart-enabled=true\n"
        )
        desktop.write_text(entry, encoding="utf-8", newline="\n")
        return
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
