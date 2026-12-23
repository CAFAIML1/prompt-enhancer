"""Generates a multi-resolution Windows .ico file at assets/icon.ico."""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from prompt_enhancer.icons import create_app_icon  # noqa: E402

SIZES = [16, 24, 32, 48, 64, 128, 256]


def render_png_bytes(size: int) -> bytes:
    """Render the app icon at ``size`` pixels and return PNG-encoded bytes."""
    icon = create_app_icon(size)
    pixmap = icon.pixmap(size, size)
    image = pixmap.toImage()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def build_ico(out_path: Path) -> None:
    """Write a PNG-in-ICO file containing all sizes in ``SIZES``."""
    frames = [(s, render_png_bytes(s)) for s in SIZES]
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # ICONDIR header: reserved=0, type=1 (icon), count=len(frames)
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    blobs = []
    for size, png in frames:
        w = 0 if size >= 256 else size
        h = 0 if size >= 256 else size
        # bWidth, bHeight, bColorCount, bReserved, wPlanes, wBitCount, dwBytesInRes, dwImageOffset
        entries.append(struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(png), offset))
        blobs.append(png)
        offset += len(png)

    out_path.write_bytes(header + b"".join(entries) + b"".join(blobs))


def main() -> int:
    _app = QGuiApplication(sys.argv)
    out = ROOT / "assets" / "icon.ico"
    build_ico(out)
    print(f"Generated {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
