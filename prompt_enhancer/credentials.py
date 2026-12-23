"""Secure OS credential storage backed by Windows Credential Manager or Linux Secret Service.

Fail-closed design: if the OS credential store is unavailable, ``set_credential``
raises :class:`CredentialStoreError` rather than falling back to plaintext storage.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

TARGET_PREFIX = "PromptEnhancer:api_key:"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class CredentialStoreError(RuntimeError):
    """Raised when reading, writing, or deleting a credential fails."""


@dataclass
class _TestingBackend:
    get_fn: Callable[[str], str]
    set_fn: Callable[[str, str], None]
    delete_fn: Callable[[str], bool]
    available: bool = True


_test_backend: _TestingBackend | None = None


def set_backend_for_testing(
    *,
    get_fn: Callable[[str], str] | None = None,
    set_fn: Callable[[str, str], None] | None = None,
    delete_fn: Callable[[str], bool] | None = None,
    available: bool = True,
) -> None:
    """Install an in-memory credential backend for unit tests (pass all None to reset)."""
    global _test_backend
    if get_fn is None and set_fn is None and delete_fn is None:
        _test_backend = None
        return
    _test_backend = _TestingBackend(
        get_fn=get_fn or (lambda _pid: ""),
        set_fn=set_fn or (lambda _pid, _val: None),
        delete_fn=delete_fn or (lambda _pid: False),
        available=available,
    )


def _target_name(provider_id: str) -> str:
    clean = str(provider_id or "").strip()
    if not clean:
        raise CredentialStoreError("Provider ID must not be empty.")
    return f"{TARGET_PREFIX}{clean}"


if sys.platform == "win32":
    from ctypes import wintypes

    class _FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    class _CREDENTIAL_ATTRIBUTE(ctypes.Structure):
        _fields_ = [
            ("Keyword", wintypes.LPWSTR),
            ("Flags", wintypes.DWORD),
            ("ValueSize", wintypes.DWORD),
            ("Value", ctypes.POINTER(ctypes.c_ubyte)),
        ]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.POINTER(_CREDENTIAL_ATTRIBUTE)),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _advapi32.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
    ]
    _advapi32.CredReadW.restype = wintypes.BOOL

    _advapi32.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
    _advapi32.CredWriteW.restype = wintypes.BOOL

    _advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _advapi32.CredDeleteW.restype = wintypes.BOOL

    _advapi32.CredFree.argtypes = [ctypes.c_void_p]
    _advapi32.CredFree.restype = None
else:
    _advapi32 = None


def _secret_tool_path() -> str | None:
    """Return ``secret-tool`` path on Linux when a D-Bus session bus is active."""
    if not sys.platform.startswith("linux"):
        return None
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return None
    return shutil.which("secret-tool")


def credential_store_name() -> str:
    """Return the human-readable name of the active OS credential store."""
    if sys.platform == "win32":
        return "Windows Credential Manager"
    if sys.platform.startswith("linux"):
        return "Linux Secret Service (libsecret)"
    return "OS Credential Store"


def is_credential_store_available() -> bool:
    """Return True if a secure OS credential store backend is available."""
    if _test_backend is not None:
        return _test_backend.available
    if sys.platform == "win32":
        return _advapi32 is not None
    if sys.platform.startswith("linux"):
        return bool(_secret_tool_path())
    return False


def get_credential(provider_id: str) -> str:
    """Retrieve the stored API key for ``provider_id``, or ``''`` if absent."""
    if _test_backend is not None:
        if not _test_backend.available:
            return ""
        return _test_backend.get_fn(provider_id)

    clean_pid = str(provider_id or "").strip()
    if not clean_pid:
        raise CredentialStoreError("Provider ID must not be empty.")

    if sys.platform.startswith("linux"):
        exe = _secret_tool_path()
        if not exe:
            return ""
        try:
            proc = subprocess.run(
                [exe, "lookup", "application", "prompt-enhancer", "provider", clean_pid],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CredentialStoreError(
                f"Linux Secret Service read failed for '{clean_pid}': {exc}"
            ) from exc
        if proc.returncode == 0:
            return proc.stdout.strip()
        if proc.returncode == 1:
            return ""
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise CredentialStoreError(f"Linux Secret Service read failed for '{clean_pid}': {detail}")

    if not is_credential_store_available():
        return ""

    target = _target_name(clean_pid)
    cred_ptr = ctypes.POINTER(_CREDENTIALW)()
    ok = _advapi32.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr))
    if not ok:
        err = ctypes.get_last_error()
        if err == ERROR_NOT_FOUND:
            return ""
        raise CredentialStoreError(
            f"Windows Credential Manager read failed for '{clean_pid}' (Win32 error {err})."
        )
    try:
        cred = cred_ptr.contents
        size = int(cred.CredentialBlobSize)
        if size <= 0 or not cred.CredentialBlob:
            return ""
        raw_bytes = ctypes.string_at(cred.CredentialBlob, size)
        return raw_bytes.decode("utf-16-le")
    finally:
        _advapi32.CredFree(cred_ptr)


def set_credential(provider_id: str, value: str) -> None:
    """Store ``value`` securely in the OS credential store (fails closed if unavailable)."""
    secret_val = str(value or "").strip()
    if not secret_val:
        delete_credential(provider_id)
        return

    if _test_backend is not None:
        if not _test_backend.available:
            raise CredentialStoreError(
                "Secure credential store is unavailable. "
                "Use environment variables instead of plaintext config storage."
            )
        _test_backend.set_fn(provider_id, secret_val)
        return

    clean_pid = str(provider_id or "").strip()
    if not clean_pid:
        raise CredentialStoreError("Provider ID must not be empty.")

    if sys.platform.startswith("linux"):
        exe = _secret_tool_path()
        if not exe:
            raise CredentialStoreError(
                "Linux Secret Service is unavailable. Install 'libsecret-tools' with an active "
                "D-Bus keyring session or provide API keys via environment variables."
            )
        try:
            proc = subprocess.run(
                [
                    exe,
                    "store",
                    "--label=Prompt Enhancer API key",
                    "application",
                    "prompt-enhancer",
                    "provider",
                    clean_pid,
                ],
                input=secret_val,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CredentialStoreError(
                f"Linux Secret Service write failed for '{clean_pid}': {exc}"
            ) from exc
        if proc.returncode != 0:
            detail = proc.stderr.strip() or f"exit code {proc.returncode}"
            raise CredentialStoreError(
                f"Linux Secret Service write failed for '{clean_pid}': {detail}"
            )
        return

    if not is_credential_store_available():
        raise CredentialStoreError(
            "OS credential store is unavailable on this platform. "
            "Provide API keys via environment variables instead."
        )

    target = _target_name(clean_pid)
    blob = secret_val.encode("utf-16-le")
    blob_buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)

    cred = _CREDENTIALW()
    cred.Flags = 0
    cred.Type = CRED_TYPE_GENERIC
    cred.TargetName = target
    cred.Comment = "Prompt Enhancer API key"
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = ctypes.cast(blob_buf, ctypes.POINTER(ctypes.c_ubyte))
    cred.Persist = CRED_PERSIST_LOCAL_MACHINE
    cred.UserName = clean_pid

    ok = _advapi32.CredWriteW(ctypes.byref(cred), 0)
    if not ok:
        err = ctypes.get_last_error()
        raise CredentialStoreError(
            f"Windows Credential Manager write failed for '{clean_pid}' (Win32 error {err})."
        )


def delete_credential(provider_id: str) -> bool:
    """Delete the stored API key for ``provider_id``. Returns True if deleted."""
    if _test_backend is not None:
        if not _test_backend.available:
            raise CredentialStoreError("Secure credential store is unavailable.")
        return _test_backend.delete_fn(provider_id)

    clean_pid = str(provider_id or "").strip()
    if not clean_pid:
        raise CredentialStoreError("Provider ID must not be empty.")

    if sys.platform.startswith("linux"):
        exe = _secret_tool_path()
        if not exe:
            return False
        existed = bool(get_credential(clean_pid))
        if not existed:
            return False
        try:
            proc = subprocess.run(
                [exe, "clear", "application", "prompt-enhancer", "provider", clean_pid],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CredentialStoreError(
                f"Linux Secret Service delete failed for '{clean_pid}': {exc}"
            ) from exc
        if proc.returncode != 0:
            detail = proc.stderr.strip() or f"exit code {proc.returncode}"
            raise CredentialStoreError(
                f"Linux Secret Service delete failed for '{clean_pid}': {detail}"
            )
        return True

    if not is_credential_store_available():
        return False

    target = _target_name(clean_pid)
    ok = _advapi32.CredDeleteW(target, CRED_TYPE_GENERIC, 0)
    if not ok:
        err = ctypes.get_last_error()
        if err == ERROR_NOT_FOUND:
            return False
        raise CredentialStoreError(
            f"Windows Credential Manager delete failed for '{clean_pid}' (Win32 error {err})."
        )
    return True
