#!/usr/bin/env python3
"""
amass (enum, passive only) -> RED WHALE contract v1 (docs/contract.md).

    python run.py --target example.com --out out/
    python run.py --target northwind.example --out out/ --replay fixtures/raw.txt

Passive only: no brute force, no active techniques, no API keys.
DRAFT: every flag must be verified with `amass enum -h` for the pinned release.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from redwhale_tool import main  # noqa: E402

TOOL = "amass"
VERSION_COMMAND = ["amass", "-version"]  # verify the exact flag in the image


def build_command(target):
    # VERIFY each flag. The timeout flag is in MINUTES and must end before timeoutSec (900 s = 15 min).
    # amass writes a local database: it must go under /tmp (the container root is read-only).
    return ["amass", "enum", "-passive", "-d", target, "-timeout", "12"]


def parse(raw, run, target):
    # DRAFT: adjust after seeing the real output (banner, IPs, ASN lines may appear).
    for line in raw.splitlines():
        host = line.strip()
        if host:
            run.add_subdomain(host, target)


if __name__ == "__main__":
    sys.exit(main(TOOL, parse, command=build_command, version_command=VERSION_COMMAND))