from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from gymkhana_overlay.ui.main_window import MainWindow


def _configure_logging() -> None:
    log_directory = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppLocalDataLocation
    )
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_directory:
        from pathlib import Path

        try:
            directory = Path(log_directory)
            directory.mkdir(parents=True, exist_ok=True)
            handlers.append(
                logging.FileHandler(
                    directory / "gymkhana-overlay.log", encoding="utf-8"
                )
            )
        except OSError:
            # A read-only or sandboxed application directory must not prevent startup.
            pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Gymkhana Overlay")
    app.setOrganizationName("Gymkhana Overlay")
    _configure_logging()
    logging.getLogger(__name__).info("Application startup")
    window = MainWindow()
    window.show()
    return app.exec()
