"""amass commands, time budget and parsing, without the network. Run: python -m unittest discover -s tools/subdomain/amass"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import redwhale_tool as rw  # noqa: E402
import run as amass  # noqa: E402

TARGET = "northwind.example"


def parsed(raw, target=TARGET):
    run = rw.ToolRun("amass", target)
    amass.parse(raw, run, target)
    return run


def names(run):
    return sorted(f["value"] for f in run.result()["findings"])


class FakeRunner:
    """Stands in for subprocess.run for `amass enum`: records the call, then times out, fails or succeeds."""

    def __init__(self, outcome="ok", returncode=0, stderr=""):
        self.outcome, self.returncode, self.stderr = outcome, returncode, stderr
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if self.outcome == "timeout":
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        if self.outcome == "missing":
            raise FileNotFoundError(cmd[0])
        return subprocess.CompletedProcess(cmd, self.returncode, "", self.stderr)


class Commands(unittest.TestCase):
    def test_enum_argv(self):
        self.assertEqual(amass.enum_command(TARGET),
                         ["amass", "enum", "-d", TARGET, "-timeout", "3", "-silent", "-nocolor"])

    def test_never_active_brute_force_or_alterations(self):
        cmd = amass.enum_command(TARGET)
        for flag in ("-active", "-brute", "-alts", "-w", "-wm", "-aw", "-awm", "-p", "-addr", "-cidr", "-asn",
                     "-config", "-r", "-tr", "-rf", "-trf"):
            self.assertNotIn(flag, cmd)
        self.assertEqual(cmd.count(TARGET), 1)

    def test_subs_argv(self):
        self.assertEqual(amass.subs_command(TARGET), ["amass", "subs", "-names", "-d", TARGET, "-nocolor"])


class Fetch(unittest.TestCase):
    def fetch(self, runner, timeout=870, subs_out="api.northwind.example\n"):
        run = rw.ToolRun("amass", TARGET)
        subs_calls = []

        def fake_run_command(cmd, timeout=None):
            subs_calls.append((cmd, timeout))
            return subs_out

        run.run_command = fake_run_command
        raw = amass.fetch(TARGET, run, timeout, runner=runner)
        return run, raw, subs_calls

    def test_enum_gets_the_budget_minus_subs_and_spare_time(self):
        runner = FakeRunner()
        run, raw, subs = self.fetch(runner, timeout=870)
        self.assertEqual(runner.calls[0][1]["timeout"], 870 - amass.SUBS_SECONDS - amass.SPARE_SECONDS)
        self.assertEqual(subs, [(amass.subs_command(TARGET), amass.SUBS_SECONDS)])
        self.assertEqual(raw, "api.northwind.example\n")
        self.assertEqual(run.command, "amass enum -d northwind.example -timeout 3 -silent -nocolor ; "
                                      "amass subs -names -d northwind.example -nocolor")
        self.assertEqual(run.errors, [])

    def test_a_short_budget_still_gives_enum_a_minute(self):
        runner = FakeRunner()
        self.fetch(runner, timeout=30)
        self.assertEqual(runner.calls[0][1]["timeout"], 60)

    def test_reaching_the_budget_is_normal_and_the_names_are_still_read(self):
        run, raw, subs = self.fetch(FakeRunner("timeout"))
        self.assertEqual(len(subs), 1)
        self.assertEqual(raw, "api.northwind.example\n")
        self.assertEqual(run.errors, [])

    def test_enum_failing_is_an_error_but_what_it_stored_is_read(self):
        run, raw, subs = self.fetch(FakeRunner(returncode=1, stderr="Failed to create a session with the Amass engine"))
        self.assertEqual(len(subs), 1)
        self.assertEqual(len(run.errors), 1)
        self.assertIn("Failed to create a session", run.errors[0])

    def test_no_amass_binary_stops_before_subs(self):
        run, raw, subs = self.fetch(FakeRunner("missing"))
        self.assertEqual((raw, subs), ("", []))
        self.assertIn("not found", run.errors[0])


class Parse(unittest.TestCase):
    def test_one_name_per_line(self):
        run = parsed("api.northwind.example\nmail.northwind.example\n")
        self.assertEqual(names(run), ["api.northwind.example", "mail.northwind.example"])
        self.assertEqual(run.errors, [])

    def test_no_names_message_is_not_a_name(self):
        run = parsed("No names were discovered\n")
        self.assertEqual(run.result()["findings"], [])
        self.assertEqual(run.ignored, 0)
        self.assertEqual(run.result()["status"], "success")

    def test_apex_wildcards_and_other_domains_are_skipped(self):
        run = parsed("northwind.example\n*.northwind.example\nns1.northwind-dns.example\nxnorthwind.example\n"
                     "www.northwind.example\n")
        self.assertEqual(names(run), ["www.northwind.example"])
        self.assertEqual(run.ignored, 4)

    def test_addresses_after_the_name_are_dropped(self):
        # `amass subs -ip` would print "name ip,ip"; with -names alone it doesn't, but only the name is ever kept
        run = parsed("www.northwind.example 198.18.0.10,2001:db8::10\n")
        self.assertEqual(names(run), ["www.northwind.example"])

    def test_duplicates_case_trailing_dot_and_blank_lines(self):
        run = parsed("www.northwind.example\n\nWWW.Northwind.Example\nwww.northwind.example.\n   \n")
        self.assertEqual(names(run), ["www.northwind.example"])

    def test_banner_or_progress_text_never_becomes_a_name(self):
        # -silent keeps these off stdout; if an amass update printed them there, they must still not be names
        run = parsed("OWASP Amass Project v5.1.3                  https://github.com/owasp-amass/amass\n"
                     "1142 / 1164 [-------->_] 98.11% 0 p/s\n24 names discovered\nwww.northwind.example\n")
        self.assertEqual(names(run), ["www.northwind.example"])


if __name__ == "__main__":
    unittest.main()
