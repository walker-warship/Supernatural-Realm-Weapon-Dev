#!/usr/bin/env python3
"""Double-click or run:  python weapon_designer.py   (Windows: py weapon_designer.py)"""
import sys

if sys.version_info < (3, 8):
    sys.exit("This tool needs Python 3.8 or newer. Get it free at https://www.python.org/downloads/")

from weapon_balance.cli import main

if __name__ == "__main__":
    sys.exit(main())
