from __future__ import annotations

import os
import sys

try:
    if sys.platform == "win32":
        from textual.drivers.windows_driver import WindowsDriver as _BaseDriver
    else:
        from textual.drivers.linux_driver import LinuxDriver as _BaseDriver
except ImportError as exc:  # pragma: no cover - exercised when Textual is missing
    raise RuntimeError("Textual is required for the Mini Code interactive UI.") from exc


class NoAltScreenDriver(_BaseDriver):
    def start_application_mode(self):
        try:
            rows = os.get_terminal_size().lines
        except OSError:
            rows = 24
        sys.stdout.write("\n" * rows)
        sys.stdout.flush()
        super().start_application_mode()

    def write(self, data: str) -> None:
        data = data.replace("\x1b[?1049h", "").replace("\x1b[?1049l", "")
        if data:
            super().write(data)
