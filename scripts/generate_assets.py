"""Generate README visual assets (assets/icon.png and assets/screenshot-dark.png)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from prompt_enhancer.config import default_config  # noqa: E402
from prompt_enhancer.icons import create_app_icon  # noqa: E402
from prompt_enhancer.main_window import MainWindow  # noqa: E402
from prompt_enhancer.styles import get_stylesheet  # noqa: E402

DEMO_SOURCE = (
    "Потрібно додати retry з exponential backoff для HTTP-клієнта в api.py, "
    "якщо сервер повертає 429 або 503. Не більше 3 спроб, і логи мають бути англійською."
)

DEMO_OUTPUT = """### Goal
Add retry logic with exponential backoff to the HTTP client in `api.py`
for transient `429` and `503` responses.

### Requirements
- Retry failed requests only on HTTP status codes `429` and `503`.
- Limit retries to a maximum of 3 attempts per request.
- Log retry attempts and final failures in English.

### Constraints
- Do not alter behavior for non-retryable HTTP errors (e.g., `400`, `401`, `404`).

Reply in Ukrainian."""


def main() -> int:
    app = QApplication(sys.argv)
    assets_dir = ROOT / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    icon_png = assets_dir / "icon.png"
    icon = create_app_icon(128)
    icon.pixmap(128, 128).save(str(icon_png), "PNG")

    app.setStyleSheet(get_stylesheet("dark"))
    win = MainWindow(default_config())
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    win.resize(960, 680)
    win.src_edit.setPlainText(DEMO_SOURCE)
    win.out_edit.setPlainText(DEMO_OUTPUT)
    win._record_history("coding_agent", "gemini-flash-lite-latest", DEMO_SOURCE, DEMO_OUTPUT)
    win.set_status(
        "Done in 0.9s (gemini-flash-lite-latest · 118→104 tok · ~<$0.0001 est.).",
        "success",
    )
    win.show()
    app.processEvents()

    screenshot = assets_dir / "screenshot-dark.png"
    win.grab().save(str(screenshot), "PNG")
    win.close()

    print(f"Generated {icon_png} ({icon_png.stat().st_size} bytes)")
    print(f"Generated {screenshot} ({screenshot.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
