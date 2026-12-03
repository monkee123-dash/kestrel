"""Entry point for the packaged desktop app (PyInstaller)."""

import multiprocessing
import sys

from kestrel.desktop import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
