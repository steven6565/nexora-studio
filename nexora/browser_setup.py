"""Install the Chromium build Playwright needs, including from a frozen EXE."""

from __future__ import annotations

import subprocess
import sys


def install_chromium() -> int:
    try:
        from playwright._impl._driver import compute_driver_executable, get_driver_env
    except Exception as exc:  # pragma: no cover - depends on install
        print(f"Playwright is not available: {exc}", file=sys.stderr)
        return 2
    try:
        node, cli = compute_driver_executable()
        result = subprocess.run(
            [str(node), str(cli), "install", "chromium"],
            env=get_driver_env(),
            check=False,
        )
        return result.returncode
    except Exception as exc:  # pragma: no cover - depends on install
        print(f"Chromium installation failed: {exc}", file=sys.stderr)
        return 3
