"""Command-line entry point and application startup for Friction Logger."""

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox

from main_window import MainWindow
from storage import EntryStore


def main():
    parser = argparse.ArgumentParser(description="Log and browse everyday friction.")
    parser.add_argument("--data-file", type=Path, help="Use a specific JSON file instead of your normal entries.")
    args = parser.parse_args()
    app = QApplication(sys.argv)
    app_font = app.font()
    app_font.setBold(True)
    app.setFont(app_font)
    # Retain the original data directory so existing entries remain available.
    app.setApplicationName("PC Friction Logger")
    data_path = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    app.setApplicationName("Friction Logger")
    try:
        store = EntryStore(args.data_file if args.data_file is not None else data_path / "entries.json")
    except (OSError, ValueError) as error:
        QMessageBox.critical(None, "Couldn't open entries", f"{error}\n\nYour existing file has not been changed.")
        return 1
    window = MainWindow(store)
    if args.data_file is not None:
        window.setWindowTitle(f"Friction Logger — {args.data_file.name}")
    window.show()
    return app.exec()



if __name__ == "__main__":
    sys.exit(main())
