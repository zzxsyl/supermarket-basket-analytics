"""Start the interactive command-line application.

    python main.py          # menu
    python evidence.py      # regenerate all report evidence and charts
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from basket_system.app import BasketApp  # noqa: E402
from basket_system.user_interface import UserInterface  # noqa: E402


def main() -> None:
    app = BasketApp()
    app.log.info("Session started")
    try:
        UserInterface(app).run()
    except (KeyboardInterrupt, EOFError):
        app.log.info("Session interrupted by user")
        print("\nExiting.")


if __name__ == "__main__":
    main()
