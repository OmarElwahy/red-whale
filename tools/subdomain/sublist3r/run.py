#!/usr/bin/env python3
"""
sublist3r -> RED WHALE contract v1 (docs/contract.md). Same shape as tools/subdomain/assetfinder/run.py.

    python run.py --target example.com --out out/
    python run.py --target northwind.example --out out/ --replay fixtures/raw.txt

sublist3r has no JSON mode, so this is the text case. Passive only:
never -b (brute force), never -p (port scan), only search engines that need no API key.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from redwhale_tool import main  # noqa: E402

TOOL = "sublist3r"
# sublist3r has no version flag; the exact version is pinned in the Dockerfile.
VERSION_COMMAND = None

# Search engines only. Keep in sync with "external" in tool.json.
ENGINES = "baidu,yahoo,bing,ask"

# Keep only lines shaped like a hostname (drops the banner and progress lines).
HOST_LINE = re.compile(r"^[A-Za-z0-9*_.-]+\.[A-Za-z0-9-]+$")


def build_command(target):
    # Deliberately absent: -b (brute force) and -p (port scan).
    return ["sublist3r", "-d", target, "-e", ENGINES, "-n"]


def parse(raw, run, target):
    for line in raw.splitlines():
        host = line.strip()
        if host and HOST_LINE.match(host):
            run.add_subdomain(host, target)


if __name__ == "__main__":
    sys.exit(main(TOOL, parse, command=build_command, version_command=VERSION_COMMAND))