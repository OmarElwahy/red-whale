"""sublist3r command and parsing, without the network. Run: python -m unittest discover -s tools/subdomain/sublist3r"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import redwhale_tool as rw  # noqa: E402
import run as sublist3r  # noqa: E402

TARGET = "northwind.example"

# What sublist3r prints with -n (the banner's art shortened; the rest exactly as it writes it).
BANNER = """
                 ____        _     _ _     _   _____
                |____/ \\__,_|_.__/|_|_|___/\\__|____/|_|

                # Coded By Ahmed Aboul-Ela - @aboul3la

[-] Enumerating subdomains now for northwind.example
[-] Searching now in Baidu..
[-] Searching now in Netcraft..
"""


def parsed(raw, target=TARGET):
    run = rw.ToolRun("sublist3r", target)
    sublist3r.parse(raw, run, target)
    return run


def names(run):
    return sorted(f["value"] for f in run.result()["findings"])


class Command(unittest.TestCase):
    def test_argv(self):
        self.assertEqual(sublist3r.build_command(TARGET), [
            "/opt/sublist3r/bin/sublist3r", "-d", TARGET, "-e", "baidu,yahoo,bing,ask,netcraft", "-n"])

    def test_never_brute_force_port_scan_or_keyed_engines(self):
        cmd = sublist3r.build_command(TARGET)
        for flag in ("-b", "--bruteforce", "-p", "--ports", "-t", "--threads", "-o", "--output", "-v"):
            self.assertNotIn(flag, cmd)
        engines = cmd[cmd.index("-e") + 1].split(",")
        # virustotal, dnsdumpster, passivedns, threatcrowd, ssl and google are left out on purpose (see run.py)
        self.assertEqual(engines, ["baidu", "yahoo", "bing", "ask", "netcraft"])


class Parse(unittest.TestCase):
    def test_banner_progress_and_total_lines_are_ignored(self):
        run = parsed(BANNER + "[-] Total Unique Subdomains Found: 2\nwww.northwind.example\nwww2.northwind.example\n")
        self.assertEqual(names(run), ["www.northwind.example", "www2.northwind.example"])
        self.assertEqual(run.ignored, 0)
        self.assertEqual(run.errors, [])

    def test_nothing_found(self):
        run = parsed(BANNER)
        self.assertEqual(run.result()["findings"], [])
        self.assertEqual(run.result()["status"], "success")

    def test_wildcards_apex_and_other_domains_are_skipped(self):
        run = parsed("*.northwind.example\nnorthwind.example\nmail.northwind-corp.example\nxnorthwind.example\n"
                     "api.northwind.example\n")
        self.assertEqual(names(run), ["api.northwind.example"])
        self.assertEqual(run.ignored, 4)

    def test_duplicates_and_case_merge(self):
        run = parsed("www.northwind.example\nWWW.Northwind.Example\n  www.northwind.example  \n")
        self.assertEqual(names(run), ["www.northwind.example"])

    def test_every_finding_hangs_off_the_domain(self):
        run = parsed("a.b.northwind.example\n")
        (finding,) = run.result()["findings"]
        self.assertEqual(finding["type"], "subdomain")
        self.assertEqual(finding["parent"]["value"], TARGET)

    def test_a_traceback_from_a_crashed_engine_is_not_a_name(self):
        # dnsdumpster (not used) crashes with an IndexError; any engine's traceback must not become a finding
        run = parsed('Traceback (most recent call last):\n  File "sublist3r.py", line 600, in run\n'
                     "IndexError: list index out of range\nwww.northwind.example\n")
        self.assertEqual(names(run), ["www.northwind.example"])


if __name__ == "__main__":
    unittest.main()
