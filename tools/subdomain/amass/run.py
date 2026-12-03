#!/usr/bin/env python3
"""
amass (v5, enum without -active/-brute/-alts) -> RED WHALE contract v1 (docs/contract.md).

    python run.py --target example.com --out out/
    python run.py --target northwind.example --out out/ --replay fixtures/raw.txt

amass v5 is two programs in one binary: `amass enum` starts the collection engine (a background process, `amass
engine`), hands it the domain and shows only a progress bar; the names go into the engine's asset database, under
$HOME/.config/amass (HOME=/tmp in the image: the tmpfs). `amass subs -names` then prints them, one per line. So this
script runs both (fetch= instead of command=), and the raw output is what `amass subs` printed.

What amass does without -active: asks its public data sources (no API keys configured) and resolves every name it
finds (A, AAAA, CNAME, NS, MX, SRV, TXT) through public resolvers built into it (8.8.8.8, 1.1.1.1, ...); it has no
switch to turn resolving off, and -passive is a deprecated no-op in v5. No brute forcing, no name alterations, no
zone transfers, certificate grabs, HTTP probes or JARM (those need -active).
"""

import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from redwhale_tool import log, main  # noqa: E402

TOOL = "amass"
VERSION_COMMAND = ["amass", "-version"]

# -timeout is "minutes to run without progress" (an idle limit, not a total): the total is our own budget below.
IDLE_MINUTES = 3
SUBS_SECONDS = 60  # reading the names back from the database
SPARE_SECONDS = 30  # writing raw.txt/result.json before the runner's kill


def enum_command(target):
    # -silent: no progress bar (it redraws on stderr every 2 seconds); -nocolor: plain text
    return ["amass", "enum", "-d", target, "-timeout", str(IDLE_MINUTES), "-silent", "-nocolor"]


def subs_command(target):
    # -names: just the names, one per line (no IPs, no ASN table)
    return ["amass", "subs", "-names", "-d", target, "-nocolor"]


def run_enum(cmd, run, budget, runner=subprocess.run):
    """
    Run `amass enum` for at most `budget` seconds. Reaching the budget is how it normally ends: the engine keeps
    finding small bits of work (a real run against a small domain was still at 98% after 11 minutes), so its idle
    -timeout rarely fires. What it found is in the database either way, so that is logged, not an error.
    """
    log(f"[run] {shlex.join(cmd)} (at most {budget}s)")
    try:
        proc = runner(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=budget,
                      stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        run.error(f"'{cmd[0]}' not found; is it installed and on PATH?")
        return False
    except subprocess.TimeoutExpired:
        log(f"amass enum stopped after {budget}s (its time budget); reading back what it found")
        return True
    except OSError as e:
        run.error(str(e))
        return False
    if proc.stderr.strip():
        log(proc.stderr.rstrip()[-4000:])
    if proc.returncode != 0:
        run.error(f"amass enum: exit code {proc.returncode}: {proc.stderr.strip()[-300:]}")
    return True


def fetch(target, run, timeout, runner=subprocess.run):
    enum_budget = max(60, timeout - SUBS_SECONDS - SPARE_SECONDS)
    if not run_enum(enum_command(target), run, enum_budget, runner):
        run.command = shlex.join(enum_command(target))
        return ""
    # The engine (a background process) keeps the database until the container stops, so the names are read back
    # even when enum was stopped or failed part-way.
    raw = run.run_command(subs_command(target), timeout=SUBS_SECONDS)
    run.command = f"{shlex.join(enum_command(target))} ; {shlex.join(subs_command(target))}"
    return raw


def parse(raw, run, target):
    # One name per line; "No names were discovered" when there are none. The list includes the domain itself and
    # can include names outside it: add_subdomain() skips those (and wildcards) without an error.
    for line in raw.splitlines():
        parts = line.split()
        if not parts or line.strip() == "No names were discovered":
            continue
        run.add_subdomain(parts[0], target)


if __name__ == "__main__":
    sys.exit(main(TOOL, parse, fetch=fetch, version_command=VERSION_COMMAND))
