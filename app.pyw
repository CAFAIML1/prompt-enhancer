"""Primary GUI entry point for Prompt Enhancer (runs windowed / PyInstaller .exe)."""

import ctypes
import sys
import traceback


def _show_fatal_error(exc: BaseException) -> None:
    raw = f"{exc}\n\n{traceback.format_exc()}"[:1800]
    try:
        from prompt_enhancer.security import redact_secrets

        msg = redact_secrets(raw, level="balanced")
    except Exception:
        msg = raw
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, msg, "Prompt Enhancer — Fatal Error", 0x10)
        except Exception:
            pass
    else:
        print(f"Prompt Enhancer — Fatal Error:\n{msg}", file=sys.stderr)


if __name__ == "__main__":
    try:
        from prompt_enhancer.app import main

        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        _show_fatal_error(exc)
        sys.exit(1)
