#!/usr/bin/env python3
"""Nexora Studio launcher."""

from __future__ import annotations

import sys


def _handle_cli() -> None:
    if "--version" in sys.argv:
        from nexora.version import __version__

        print(f"Nexora Studio {__version__}")
        raise SystemExit(0)
    if "--install-browser" in sys.argv:
        from nexora.browser_setup import install_chromium

        raise SystemExit(install_chromium())


if __name__ == "__main__":
    _handle_cli()
    from nexora.app import main

    sys.exit(main())
