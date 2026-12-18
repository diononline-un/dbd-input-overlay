from __future__ import annotations

import sys


def run(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        from dbd_overlay.win_app import main as win_main

        return win_main(argv)
    from dbd_overlay.app import main as linux_main

    return linux_main(argv)


if __name__ == "__main__":
    raise SystemExit(run())
