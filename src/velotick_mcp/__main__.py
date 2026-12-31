"""Run the local stdio server. No user input or exceptions go to stderr."""

import sys

from . import __version__
from .server import serve


def main() -> int:
    if sys.argv[1:] == ["--version"]:
        print(__version__)
        return 0
    if len(sys.argv) != 1:
        return 2
    try:
        serve(sys.stdin.buffer, sys.stdout.buffer)
    except (KeyboardInterrupt, BrokenPipeError):
        return 0
    except Exception:  # noqa: BLE001 - never expose internal errors to the host
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
