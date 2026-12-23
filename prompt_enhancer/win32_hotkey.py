"""Win32 global hotkey registration, sleep/wake recovery, clipboard preservation, and focus helpers.

On non-Windows platforms, Win32-specific calls degrade safely to no-ops so the
package can still be imported and tested in cross-platform CI environments.
"""

from __future__ import annotations

import ctypes
import re
import sys
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, QMimeData
from PySide6.QtGui import QClipboard

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312
WM_POWERBROADCAST = 0x0218
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
_RESUME_EVENTS = {PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC}

VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x12, 0x5B, 0x5C
VK_C = 0x43
KEYEVENTF_KEYUP = 0x2
INPUT_KEYBOARD = 1

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040

# Terminals: sending Ctrl+C without a selection interrupts the running program.
CONSOLE_CLASSES = {
    "ConsoleWindowClass",
    "CASCADIA_HOSTING_WINDOW_CLASS",
    "mintty",
    "VirtualConsoleClass",
}

if sys.platform == "win32":
    from ctypes import wintypes

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("padding", ctypes.c_byte * 32)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]

    user32: Any = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClipboardSequenceNumber.restype = wintypes.DWORD

    HWND_TOPMOST: Any = wintypes.HWND(-1)
    HWND_NOTOPMOST: Any = wintypes.HWND(-2)
else:
    wintypes = None  # type: ignore[assignment]
    user32 = None
    HWND_TOPMOST = None
    HWND_NOTOPMOST = None


def parse_hotkey(spec: str) -> tuple[int, int]:
    """Parse a hotkey specification such as ``'ctrl+alt+e'`` into ``(mods, vk)``."""
    mods, vk = 0, None
    for part in spec.lower().replace(" ", "").split("+"):
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part == "win":
            mods |= MOD_WIN
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", part):
            vk = 0x70 + int(part[1:]) - 1
        elif part == "space":
            vk = 0x20
        else:
            raise ValueError(f"Unknown hotkey part: {part!r}")
    if vk is None or mods == 0:
        raise ValueError(f"Hotkey must have at least one modifier and one key: {spec!r}")
    return mods, vk


def wait_modifiers_released(
    extra_vk: int | None,
    timeout: float = 0.45,
    process_events: Callable[[], None] | None = None,
) -> None:
    """Wait briefly until hotkey modifier keys are released before injecting Ctrl+C."""
    if user32 is None:
        return
    keys = [VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN]
    if extra_vk:
        keys.append(extra_vk)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not any(user32.GetAsyncKeyState(k) & 0x8000 for k in keys):
            return
        if process_events is not None:
            process_events()
        time.sleep(0.015)


def window_class(hwnd: int) -> str:
    """Return the Win32 window class name for ``hwnd``."""
    if user32 is None or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def get_foreground_window() -> int:
    """Return the handle of the currently focused window, or 0."""
    if user32 is None:
        return 0
    return int(user32.GetForegroundWindow() or 0)


def bring_to_foreground(hwnd: int) -> None:
    """Restore keyboard focus to the given window handle."""
    if user32 is not None and hwnd:
        user32.SetForegroundWindow(hwnd)


def force_activate_window(hwnd: int) -> None:
    """Bring the application window to the foreground reliably on Windows."""
    if user32 is None or not hwnd:
        return
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
    user32.SetForegroundWindow(hwnd)


def send_ctrl_c() -> None:
    """Simulate a Ctrl+C keystroke using Win32 ``SendInput``."""
    if user32 is None:
        return
    seq = [
        (VK_CONTROL, 0),
        (VK_C, 0),
        (VK_C, KEYEVENTF_KEYUP),
        (VK_CONTROL, KEYEVENTF_KEYUP),
    ]
    arr = (_INPUT * len(seq))()
    for idx, (vk, flags) in enumerate(seq):
        arr[idx].type = INPUT_KEYBOARD
        arr[idx].u.ki.wVk = vk
        arr[idx].u.ki.dwFlags = flags
    user32.SendInput(len(seq), arr, ctypes.sizeof(_INPUT))


def snapshot_clipboard(app_clipboard: Any) -> dict[str, Any] | None:
    """Deep-copy supported clipboard formats into memory for later restoration."""
    try:
        mime = app_clipboard.mimeData()
        if mime is None:
            return None
        snap: dict[str, Any] = {}
        if mime.hasText():
            snap["text"] = str(mime.text())
        if mime.hasHtml():
            snap["html"] = str(mime.html())
        if mime.hasUrls():
            snap["urls"] = list(mime.urls())
        if mime.hasImage():
            image = app_clipboard.image()
            if image is not None and not image.isNull():
                snap["image"] = image.copy()
        return snap or None
    except (AttributeError, RuntimeError):
        return None


def restore_clipboard(app_clipboard: Any, snapshot: dict[str, Any] | None) -> None:
    """Restore a clipboard snapshot captured with :func:`snapshot_clipboard`."""
    if not snapshot:
        return
    try:
        mime = QMimeData()
        if "text" in snapshot:
            mime.setText(snapshot["text"])
        if "html" in snapshot:
            mime.setHtml(snapshot["html"])
        if "urls" in snapshot:
            mime.setUrls(snapshot["urls"])
        if "image" in snapshot:
            mime.setImageData(snapshot["image"])
        app_clipboard.setMimeData(mime)
    except (AttributeError, RuntimeError):
        pass


def grab_selection_text(
    app_clipboard: Any,
    extra_vk: int | None,
    timeout: float = 0.55,
    preserve_clipboard: bool = True,
    process_events: Callable[[], None] | None = None,
) -> str:
    """Copy the current selection from the foreground window and return its text.

    When ``preserve_clipboard`` is True, the user's previous clipboard contents
    are saved before ``Ctrl+C`` and restored immediately after reading.
    """
    if user32 is None:
        if sys.platform.startswith("linux"):
            try:
                if app_clipboard.supportsSelection():
                    return str(app_clipboard.text(QClipboard.Mode.Selection) or "")
            except (AttributeError, RuntimeError):
                return ""
        return ""
    previous = snapshot_clipboard(app_clipboard) if preserve_clipboard else None
    wait_modifiers_released(extra_vk, process_events=process_events)
    before = user32.GetClipboardSequenceNumber()
    send_ctrl_c()
    end = time.monotonic() + timeout
    captured = ""
    changed = False
    while time.monotonic() < end:
        if user32.GetClipboardSequenceNumber() != before:
            changed = True
            time.sleep(0.05)
            try:
                captured = app_clipboard.text() or ""
            except RuntimeError:
                captured = ""
            break
        if process_events is not None:
            process_events()
        time.sleep(0.02)
    if changed and preserve_clipboard and previous is not None:
        restore_clipboard(app_clipboard, previous)
    return captured


class GlobalHotkeyFilter(QAbstractNativeEventFilter):
    """Qt native event filter dispatching Win32 ``WM_HOTKEY`` and wake recovery."""

    def __init__(self, hwnd: int, callback: Callable[[], None], hotkey_id: int = 1):
        super().__init__()
        self.hwnd = int(hwnd)
        self.hotkey_id = hotkey_id
        self.callback = callback
        self.registered = False
        self.vk: int | None = None
        self.current_spec = ""
        self._desired_spec = ""

    def register(self, spec: str) -> tuple[bool, str]:
        """Register or replace the global hotkey. Returns ``(ok, error_message)``."""
        try:
            mods, vk = parse_hotkey(spec)
        except ValueError as e:
            return False, str(e)

        self._desired_spec = spec
        if user32 is None:
            return False, "Global hotkeys are only supported on Windows."

        prev_spec = self.current_spec
        self.unregister(keep_desired=True)
        ok = bool(user32.RegisterHotKey(self.hwnd, self.hotkey_id, mods | MOD_NOREPEAT, vk))
        if ok:
            self.registered = True
            self.vk = vk
            self.current_spec = spec
            return True, ""

        err = ctypes.get_last_error()
        # Restore previous hotkey if re-registration failed
        if prev_spec:
            try:
                p_mods, p_vk = parse_hotkey(prev_spec)
                if user32.RegisterHotKey(self.hwnd, self.hotkey_id, p_mods | MOD_NOREPEAT, p_vk):
                    self.registered = True
                    self.vk = p_vk
                    self.current_spec = prev_spec
            except ValueError:
                pass
        return (
            False,
            f"Cannot register hotkey '{spec}' (Win32 error {err}). It may be used by another app.",
        )

    def unregister(self, *, keep_desired: bool = False) -> None:
        """Unregister the currently active global hotkey, if any."""
        if user32 is not None and self.registered:
            user32.UnregisterHotKey(self.hwnd, self.hotkey_id)
        self.registered = False
        self.vk = None
        self.current_spec = ""
        if not keep_desired:
            self._desired_spec = ""

    def reregister(self) -> bool:
        """Re-register the desired hotkey (preserving spec even after transient failure)."""
        target_spec = self._desired_spec or self.current_spec
        if not target_spec:
            return False
        ok, _err = self.register(target_spec)
        return ok

    def nativeEventFilter(self, eventType: Any, message: Any) -> tuple[bool, int]:  # noqa: N802
        """Dispatch matching ``WM_HOTKEY`` events and recover hotkeys on resume."""
        if user32 is None or wintypes is None:
            return False, 0
        try:
            if bytes(eventType) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == self.hotkey_id:
                    self.callback()
                    return True, 0
                if msg.message == WM_POWERBROADCAST and msg.wParam in _RESUME_EVENTS:
                    self.reregister()
        except (TypeError, ValueError, OSError):
            pass
        return False, 0
