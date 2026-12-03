#!/usr/bin/env python3
"""
sublist3r -> RED WHALE contract v1 (docs/contract.md). Same shape as tools/subdomain/assetfinder/run.py.

    python run.py --target example.com --out out/
    python run.py --target northwind.example --out out/ --replay fixtures/raw.txt

sublist3r has no JSON mode, so this is the text case. Passive only:
never -b (brute force), never -p (port scan), only engines that need no API key.

Its output (stdout, with -n: no colour): the banner, "[-] ..." progress lines, "[-] Total Unique Subdomains Found: N",
then the names, one per line, sorted. It prints nothing after the progress lines when it finds no names.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from redwhale_tool import main  # noqa: E402

TOOL = "sublist3r"
SUBLIST3R = "/opt/sublist3r/bin/sublist3r"  # its own venv in the image (tools/subdomain/Dockerfile)
# sublist3r has no version flag: ask the venv for the installed package's version.
VERSION_COMMAND = ["/opt/sublist3r/bin/python", "-I", "-c",
                   "import importlib.metadata as m; print(m.version('Sublist3r'))"]

# Keyless engines only. Keep in sync with "external" in tool.json. Checked 2026-12-03 against a real domain: only
# netcraft returned names; baidu (captcha page), yahoo (connection cut), ask (404) and bing (sublist3r's 2020 parser
# no longer matches its page) returned none, but cost nothing and are kept in case they answer again.
ENGINES = "baidu,yahoo,bing,ask,netcraft"

# Keep only lines shaped like a hostname (drops the banner, progress and total lines).
HOST_LINE = re.compile(r"^[A-Za-z0-9*_.-]+\.[A-Za-z0-9-]+$")


def build_command(target):
    # Deliberately absent: -b (brute force) and -p (port scan).
    return [SUBLIST3R, "-d", target, "-e", ENGINES, "-n"]


def parse(raw, run, target):
    for line in raw.splitlines():
        host = line.strip()
        if host and HOST_LINE.match(host):
            run.add_subdomain(host, target)


if __name__ == "__main__":
    sys.exit(main(TOOL, parse, command=build_command, version_command=VERSION_COMMAND))
