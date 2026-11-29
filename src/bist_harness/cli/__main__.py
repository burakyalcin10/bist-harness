"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

``bist`` entry point. For now a stub that prints the logo; the splash and the interactive
session are built on top of this in later tasks.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bist", description="BIST Harness terminal")
    parser.add_argument("--no-color", action="store_true", help="plain text, ASCII logo")
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))

    from bist_harness.cli import logo

    lines = list(logo.ASCII_LOGO) if args.no_color else logo.render()
    try:
        print("\n".join(lines))
    except UnicodeEncodeError:  # console without UTF-8: fall back to plain ASCII
        print("\n".join(logo.ASCII_LOGO))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
