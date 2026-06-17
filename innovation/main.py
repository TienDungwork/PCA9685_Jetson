"""Entry point — robot arm camera teleoperation."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from src.app import PoseApp


def _configure_qt_platform() -> None:
    """Use PyQt5 plugins; opencv-python bundles Qt plugins that break xcb on Linux."""
    os.environ.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)
    import PyQt5

    plugins = Path(PyQt5.__file__).resolve().parent / "Qt5" / "plugins"
    if plugins.is_dir():
        os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plugins)


def main() -> None:
    _configure_qt_platform()
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    try:
        pose_app = PoseApp()
        pose_app.init_model()
    except Exception as exc:
        QMessageBox.critical(None, "Khởi tạo thất bại", f"Không thể tải model:\n\n{exc}")
        sys.exit(1)
    sys.exit(pose_app.run())


if __name__ == "__main__":
    main()
