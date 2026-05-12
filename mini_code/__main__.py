from __future__ import annotations

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="mini-code",
        description="Mini Code terminal coding assistant",
    )
    parser.add_argument(
        "-p",
        metavar="PROMPT",
        default=None,
        help="Run non-interactively with a prompt",
    )
    args = parser.parse_args()

    if args.p is not None:
        print("Mini Code non-interactive mode is not implemented yet.")
        return

    print("Mini Code project skeleton is ready.")


if __name__ == "__main__":
    main()
