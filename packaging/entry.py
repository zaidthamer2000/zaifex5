"""PyInstaller entry point: no arguments -> window; otherwise the command line."""
import sys

from zaidex.cli import main

if __name__ == "__main__":
    sys.exit(main())
