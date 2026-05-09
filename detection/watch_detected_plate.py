#!/usr/bin/env python3
"""
watch_detected_plate.py

Periodically reads /tmp/detected_plate.

When the file content changes to 1, prints:

    PLATE!

By default it prints only once per transition 0 -> 1, so it does not spam stdout
while the plate remains detected.

Use --repeat to print PLATE! every polling interval while the file contains 1.

Usage:

    python watch_detected_plate.py
    python watch_detected_plate.py --file /tmp/detected_plate
    python watch_detected_plate.py --interval 0.1
    python watch_detected_plate.py --repeat
"""

import argparse
import sys
import time
from pathlib import Path


def read_detection_state(path: Path):
    try:
        content = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    except OSError as exc:
        print(f"WARNING: could not read {path}: {exc}", file=sys.stderr)
        return None

    if content == "1":
        return 1

    if content == "0":
        return 0

    if content:
        print(f"WARNING: unexpected content in {path}: {content!r}", file=sys.stderr)

    return None


def main():
    parser = argparse.ArgumentParser(
        description="Watch /tmp/detected_plate and print PLATE! when it contains 1"
    )

    parser.add_argument(
        "--file",
        default="/tmp/detected_plate",
        help="Detection state file. Default: /tmp/detected_plate",
    )

    parser.add_argument(
        "--interval",
        type=float,
        default=0.1,
        help="Polling interval in seconds. Default: 0.1",
    )

    parser.add_argument(
        "--repeat",
        action="store_true",
        help="Print PLATE! every poll while state is 1, instead of only on 0 -> 1 transition",
    )

    args = parser.parse_args()

    if args.interval <= 0:
        sys.exit("ERROR: --interval must be > 0")

    path = Path(args.file)
    last_state = None

    try:
        while True:
            state = read_detection_state(path)

            if state == 1:
                if args.repeat or last_state != 1:
                    print("PLATE!", flush=True)

            if state in (0, 1):
                last_state = state

            time.sleep(args.interval)

    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()