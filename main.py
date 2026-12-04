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
    if "--check-updates" in sys.argv:
        import asyncio

        from nexora.config import SettingsManager
        from nexora.updater import check_for_update
        from nexora.version import __version__

        settings = SettingsManager().load()
        result = asyncio.run(check_for_update(
            settings.update_repo, settings.update_channel, __version__))
        if result.error:
            print(f"Update check failed: {result.error}")
            raise SystemExit(2)
        if result.release is None:
            print(f"Up to date (v{__version__}, {result.channel} channel)")
            raise SystemExit(0)
        print(f"Update available: v{result.release.version}")
        print(result.release.html_url)
        raise SystemExit(0)


if __name__ == "__main__":
    _handle_cli()
    from nexora.app import main

    sys.exit(main())
