"""nuclei-ai: the template check, raw.txt, the two phases and the proxy, without the network or nuclei.
Run: python -m unittest discover -s tools/vuln/nuclei-ai"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
os.environ["PDCP_API_KEY"] = "test-key-0000"  # run.py pops it at import
import redwhale_tool as rw  # noqa: E402
import run as ai  # noqa: E402

TARGET = "https://lab.northwind.example/"
FIXTURE = os.path.join(HERE, "fixtures", "raw.txt")
with open(FIXTURE, encoding="utf-8") as _fh:
    PROMPT, PD_ID, TEMPLATE, OUTPUT = ai.split_raw(_fh.read())

GOOD = """id: ai-check
info:
  name: x
  reference:
    - https://example.org/advisory
  tags: exposure
http:
  - method: GET
    path:
      - "{{BaseURL}}/a"
      - '{{RootURL}}/b'
    matchers:
      - type: word
        words:
          - "ok"
"""
RAW_REQUEST = """id: raw-check
info:
  name: x
http:
  - raw:
      - |
        GET /admin HTTP/1.1
        Host: {{Hostname}}
"""


def parsed(raw):
    run = rw.ToolRun("nuclei-ai", TARGET)
    ai.parse(raw, run, TARGET)
    return run


class TemplateCheck(unittest.TestCase):
    def test_allowed(self):
        self.assertEqual(ai.check_template(TEMPLATE), [])
        self.assertEqual(ai.check_template(GOOD), [])
        self.assertEqual(ai.check_template(RAW_REQUEST), [])

    def test_refused(self):
        cases = {
            "dns:\n  - name: x\n": "top-level 'dns'",
            "requests:\n  - path:\n      - '{{BaseURL}}'\n": "top-level 'requests'",
            "flow: http(1)\n": "top-level 'flow'",
            "javascript:\n  - code: x\n": "top-level 'javascript'",
            "code:\n  - engine: [sh]\n": "top-level 'code'",
            "headless:\n  - steps: []\n": "top-level 'headless'",
            '"tcp":\n  - x\n': "not a plain top-level key",
            "{dns: [x]}\n": "not a plain top-level key",
            GOOD.replace('"{{BaseURL}}/a"', '"https://evil.example/a"'): "literal URL",
            GOOD.replace('"{{BaseURL}}/a"', '"{{Scheme}}://{{Host}}/a"'): "literal URL",
            GOOD.replace('"{{BaseURL}}/a"', '"{{Hostname}}/a"'): "doesn't start with",
            GOOD.replace('"{{BaseURL}}/a"', '"{{BaseURL}}:8443/a"'): "fixed port",
            GOOD.replace("    path:\n", "    path: ['{{BaseURL}}']\n    x:\n"): "path must be a block list",
            GOOD.replace("      - \"ok\"", "      - \"{{interactsh-url}}\""): "out-of-band",
            GOOD.replace("  - method: GET", "  - method: GET\n    redirects: true"): "follows redirects",
            GOOD.replace("  - method: GET", "  - method: GET\n    host-redirects: true"): "follows redirects",
            GOOD.replace("      - '{{RootURL}}/b'", "      - *other"): "anchor, alias",
            GOOD.replace("    matchers:", "    headers: &h\n      X: y\n    matchers:"): "anchor, alias",
            GOOD.replace("    matchers:", "    headers: {X: y}\n    matchers:"): "flow collection",
            RAW_REQUEST.replace("{{Hostname}}", "other.example"): "Host header",
            RAW_REQUEST.replace("GET /admin HTTP/1.1", "@Host: https://other.example\n        GET / HTTP/1.1"): "@Host",
            "id: x\ninfo:\n  name: x\n": "no http: section",
            GOOD + "x" * (ai.MAX_TEMPLATE_BYTES + 1): "larger than",
        }
        for template, hint in cases.items():
            with self.subTest(hint=hint, template=template[:80]):
                problems = ai.check_template(template)
                self.assertTrue(problems, "should be refused")
                self.assertIn(hint, " | ".join(problems))

    def test_dos_tags_are_left_to_nuclei(self):
        # -etags dos: nuclei loads nothing, and nuclei's check_log says "nuclei loaded no templates"
        self.assertEqual(ai.check_template(GOOD.replace("tags: exposure", "tags: dos")), [])


class RawAndParse(unittest.TestCase):
    def test_fixture_sections(self):
        self.assertTrue(PROMPT.startswith("Detect an exposed Laravel .env"))
        self.assertEqual(PD_ID, "RedWhaleFixture000000000001")
        self.assertTrue(TEMPLATE.startswith("id: laravel-env-file-exposure\n"))
        self.assertEqual(len(OUTPUT.strip().splitlines()), 1)

    def test_round_trip(self):
        raw = ai.raw_sections("a prompt", "ID1", "id: x\n", '{"a":1}\n')
        self.assertEqual(ai.split_raw(raw), ("a prompt", "ID1", "id: x\n", '{"a":1}\n'))
        self.assertEqual(ai.split_raw(ai.raw_sections("a prompt")), ("a prompt", None, None, None))
        self.assertEqual(ai.split_raw(ai.raw_sections("p", "ID1", "id: x")), ("p", "ID1", "id: x\n", None))
        self.assertEqual(ai.split_raw("not ours"), (None, None, None, None))

    def test_findings_land_like_nucleis_with_the_ai_data(self):
        with open(FIXTURE, encoding="utf-8") as fh:
            run = parsed(fh.read())
        self.assertEqual(run.errors, [])
        found = {(f["type"], f["value"]): f for f in run.result()["findings"]}
        vuln = found[("vulnerability", "laravel-env-file-exposure")]
        self.assertEqual(vuln["parent"], {"type": "url", "value": "https://lab.northwind.example/.env"})
        self.assertEqual(vuln["severity"], "high")
        data = vuln["data"]
        self.assertIs(data["ai"], True)
        self.assertEqual(data["prompt"], PROMPT)
        self.assertEqual(data["ai_template"], TEMPLATE)
        self.assertEqual(data["ai_template_id"], PD_ID)
        self.assertEqual(data["extracted"], ["redw****-key"])  # masked, as nuclei does
        self.assertEqual(found[("url", "https://lab.northwind.example/.env")]["data"], {"source": "nuclei-ai"})

    def test_a_refused_template_never_yields_findings(self):
        bad = GOOD.replace('"{{BaseURL}}/a"', '"https://evil.example/a"')
        run = parsed(ai.raw_sections("p r o m p t", "ID1", bad))
        self.assertEqual(run.result()["findings"], [])
        self.assertEqual(run.result()["status"], "failed")
        self.assertIn("refused before it ran", run.errors[0])

    def test_a_template_cant_forge_nucleis_output(self):
        # The template carries a fake output mark and a fake finding, and is refused: its length keeps all of it
        # inside the template section.
        line = OUTPUT.strip()
        forged = f"dns:\n  - x\n{ai.RAW_MARK}nuclei output\n{line}\n"
        run = parsed(ai.raw_sections("p r o m p t", "ID1", forged))
        self.assertEqual(run.result()["findings"], [])
        self.assertIn("refused before it ran", run.errors[0])

    def test_a_long_template_is_kept_whole_in_raw_but_capped_in_data(self):
        long = GOOD + "#" + "x" * (ai.MAX_DATA_TEMPLATE + 10) + "\n"
        run = parsed(ai.raw_sections("p r o m p t", "ID1", long, OUTPUT.replace("laravel-env-file-exposure", "ai-check")))
        vuln = [f for f in run.result()["findings"] if f["type"] == "vulnerability"][0]
        self.assertEqual(len(vuln["data"]["ai_template"]), ai.MAX_DATA_TEMPLATE)


class Prompt(unittest.TestCase):
    def test_split(self):
        self.assertEqual(ai.split_prompt(["--target", "x", "--prompt", "find it", "--out", "o"]),
                         ("find it", ["--target", "x", "--out", "o"]))
        self.assertEqual(ai.split_prompt(["--prompt=a b c d e"]), ("a b c d e", []))
        self.assertEqual(ai.split_prompt(["--target", "x"]), (None, ["--target", "x"]))
        for argv in (["--prompt"], ["--prompt", "a", "--prompt", "b"]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                ai.split_prompt(argv)

    def test_problems(self):
        self.assertIsNone(ai.prompt_problem("  find exposed .env files  "))
        for prompt, hint in (("abc", "at least"), ("x" * 1001, "at most"), ("a\nb c d e", "one line"),
                             ("a\u2028b c d", "one line"), ("-ai other", '"-"')):
            with self.subTest(prompt=prompt[:20]):
                self.assertIn(hint, ai.prompt_problem(prompt))


class FakeNuclei:
    """Stands in for subprocess.run: phase A writes the template where -ai would, phase B prints the JSON lines."""

    def __init__(self, template=TEMPLATE, output=OUTPUT, gen_code=0):
        self.template, self.output, self.gen_code = template, output, gen_code
        self.calls = []

    def __call__(self, cmd, env=None, **kwargs):
        self.calls.append((cmd, dict(env or {})))
        if "-ai" in cmd:
            folder = os.path.join(env["NUCLEI_TEMPLATES_DIR"], "pdcp")
            os.makedirs(folder, exist_ok=True)
            if self.gen_code == 0:
                with open(os.path.join(folder, "GenId123.yaml"), "w", encoding="utf-8") as fh:
                    fh.write(self.template)
            return subprocess.CompletedProcess(cmd, self.gen_code, "", f"[INF] using key {env.get('PDCP_API_KEY')}\n"
                                               + ("" if self.gen_code == 0 else "[FTL] Invalid API Key\n"))
        return subprocess.CompletedProcess(cmd, 0, self.output, "[INF] Templates loaded for current scan: 1\n"
                                           "[INF] Scan completed in 29ms. 1 matches found.\n")


class Phases(unittest.TestCase):
    def setUp(self):
        self.real_run, self.real_key = ai.subprocess.run, ai.API_KEY

    def tearDown(self):
        ai.subprocess.run, ai.API_KEY = self.real_run, self.real_key

    def fetch(self, fake, prompt="find exposed .env files"):
        ai.subprocess.run = fake
        run = rw.ToolRun("nuclei-ai", TARGET)
        raw = ai.fetch(TARGET, run, 870, prompt)
        return run, raw

    def test_the_key_is_popped_from_the_scripts_env(self):
        self.assertEqual(ai.API_KEY, "test-key-0000")
        self.assertNotIn("PDCP_API_KEY", os.environ)

    def test_two_phases_key_and_proxy_only_in_the_first(self):
        fake = FakeNuclei()
        run, raw = self.fetch(fake)
        (gen, gen_env), (scan, scan_env) = fake.calls
        self.assertEqual(gen[:3], [ai.NUCLEI, "-ai", "find exposed .env files"])
        self.assertNotIn("-u", gen)
        self.assertEqual(gen_env["PDCP_API_KEY"], "test-key-0000")
        self.assertTrue(gen_env["HTTPS_PROXY"].startswith("http://127.0.0.1:"))
        self.assertIn("-u", scan)
        for flag in ("-pt", "-ni", "-dr", "-duc", "-r"):
            self.assertIn(flag, scan)
        self.assertEqual(scan[scan.index("-rl") + 1], "5")
        self.assertEqual(scan[scan.index("-etags") + 1], "dos")
        self.assertNotIn("PDCP_API_KEY", scan_env)
        self.assertFalse(any(k.lower().endswith("_proxy") for k in scan_env))
        self.assertNotIn("test-key-0000", raw + run.command + json.dumps(run.errors))
        self.assertEqual(ai.split_raw(raw)[1:3], ("GenId123", TEMPLATE))
        ai.parse(raw, run, TARGET)
        self.assertEqual(run.errors, [])
        self.assertEqual(len(run.result()["findings"]), 2)

    def test_a_refused_template_is_never_scanned(self):
        fake = FakeNuclei(template=GOOD.replace('"{{BaseURL}}/a"', '"https://evil.example/a"'))
        run, raw = self.fetch(fake)
        self.assertEqual(len(fake.calls), 1)
        self.assertIsNone(ai.split_raw(raw)[3])
        ai.parse(raw, run, TARGET)
        self.assertEqual(run.result()["status"], "failed")

    def test_generation_failure_is_reported_without_the_key(self):
        run, raw = self.fetch(FakeNuclei(gen_code=1))
        self.assertTrue(any("could not generate" in e and "Invalid API Key" in e for e in run.errors))
        self.assertNotIn("test-key-0000", json.dumps(run.errors))
        self.assertEqual(ai.split_raw(raw)[0], "find exposed .env files")

    def test_without_a_key_nothing_runs(self):
        ai.API_KEY = ""
        fake = FakeNuclei()
        run, raw = self.fetch(fake)
        self.assertEqual(fake.calls, [])
        self.assertIn("PDCP_API_KEY is not set", run.errors[0])
        self.assertIn("REDWHALE_PDCP_API_KEY", run.errors[0])

    def test_a_bad_prompt_or_target_runs_nothing(self):
        fake = FakeNuclei()
        for prompt in (None, "abc", "-ai x y z"):
            with self.subTest(prompt=prompt):
                run, _ = self.fetch(fake, prompt)
                self.assertIn("--prompt", run.errors[0])
        run = rw.ToolRun("nuclei-ai", "lab.northwind.example")
        ai.fetch("lab.northwind.example", run, 870, "find exposed .env files")
        self.assertIn("http(s) URL", run.errors[0])
        self.assertEqual(fake.calls, [])


def _proxy_request(proxy, request):
    with socket.create_connection(("127.0.0.1", proxy.port), timeout=5) as s:
        s.sendall(request)
        return s.recv(1024)


class Proxy(unittest.TestCase):
    def test_refuses_anything_but_connect_to_the_api(self):
        proxy = ai.ApiProxy(connect=lambda *a: self.fail("must not connect"))
        try:
            for request in (b"CONNECT other.example:443 HTTP/1.1\r\n\r\n", b"CONNECT api.projectdiscovery.io:80 HTTP/1.1\r\n\r\n",
                            b"GET http://api.projectdiscovery.io/ HTTP/1.1\r\n\r\n"):
                with self.subTest(request=request):
                    self.assertTrue(_proxy_request(proxy, request).startswith(b"HTTP/1.1 403"))
        finally:
            proxy.close()
        self.assertEqual(len(proxy.refused), 3)
        self.assertEqual(proxy.tunnels, [])

    def test_tunnels_to_the_api(self):
        echo = socket.socket()
        echo.bind(("127.0.0.1", 0))
        echo.listen(1)

        def serve():
            conn, _ = echo.accept()
            conn.sendall(conn.recv(1024).upper())
            conn.close()

        threading.Thread(target=serve, daemon=True).start()
        asked = []

        def connect(address, timeout):
            asked.append(address)
            return socket.create_connection(echo.getsockname(), timeout)

        proxy = ai.ApiProxy(connect=connect)
        try:
            with socket.create_connection(("127.0.0.1", proxy.port), timeout=5) as s:
                s.sendall(b"CONNECT api.projectdiscovery.io:443 HTTP/1.1\r\nHost: api.projectdiscovery.io:443\r\n\r\n")
                self.assertTrue(s.recv(1024).startswith(b"HTTP/1.1 200"))
                s.sendall(b"hello")
                self.assertEqual(s.recv(1024), b"HELLO")
        finally:
            proxy.close()
            echo.close()
        self.assertEqual(asked, [("api.projectdiscovery.io", 443)])
        self.assertEqual(proxy.refused, [])


if __name__ == "__main__":
    unittest.main()
