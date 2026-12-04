"""Generate assets/nexora.ico from the in-app Nexora logo.

Run with the project's virtualenv active, from the repository root:

    python packaging/make_icon.py
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexora.ui_widgets import logo_pixmap  # noqa: E402


def png_bytes(size: int) -> bytes:
    pixmap = logo_pixmap(size)
    image = pixmap.toImage()
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def write_ico(path: Path, sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> None:
    images = [(size, png_bytes(size)) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = []
    payload = b""
    for size, data in images:
        width = 0 if size >= 256 else size
        height = 0 if size >= 256 else size
        entries.append(struct.pack("<BBBBHHII", width, height, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
        payload += data
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b"".join(entries) + payload)


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication([])
    out = ROOT / "assets" / "nexora.ico"
    write_ico(out)
    print(f"wrote {out} ({out.stat().st_size} bytes)")
    # keep `app` alive for the whole process
    _ = app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
