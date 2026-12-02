"""testssl command and parsing, without the network. Run: python -m unittest discover -s tools/tls/testssl"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import redwhale_tool as rw  # noqa: E402
import run as testssl  # noqa: E402

URL = "https://lab.northwind.example/"
PORT = "198.18.0.10:443/tcp"
IP = "198.18.0.10"
FP = "750e29c93a8329b1cd37a8f4e06881006048444212831122ad69f6e523207c3a"
FIXTURES = os.path.join(HERE, "fixtures")


def fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return fh.read()


def parsed(raw, target=URL, target_type="url", errors=()):
    run = rw.ToolRun("testssl", target)
    run.target_type = target_type
    run.errors.extend(errors)
    if not isinstance(raw, str):
        raw = json.dumps(raw)
    testssl.parse(raw, run, target)
    return run


def item(id_, finding, severity="INFO", ip=f"lab.northwind.example/{IP}", port="443", **extra):
    return {"id": id_, "ip": ip, "port": port, "severity": severity, "finding": finding, **extra}


def cert_items(fp, suffix="", trusted=True, cn="lab.northwind.example", sans=None):
    s = f" <hostCert#{suffix}>" if suffix else ""
    return [
        item(f"cert_fingerprintSHA256{s}", fp.upper()),
        item(f"cert_commonName{s}", cn, "OK"),
        item(f"cert_subjectAltName{s}", f"{cn} *.{cn}" if sans is None else sans),
        item(f"cert_caIssuers{s}", "Example CA"),
        item(f"cert_notBefore{s}", "2026-01-02 03:04"),
        item(f"cert_notAfter{s}", "2027-01-02 03:04", "OK"),
        item(f"cert_chain_of_trust{s}", "passed." if trusted else "failed (self signed).",
             "OK" if trusted else "CRITICAL"),
    ]


def by_type(run, ntype):
    return [f for f in run.result()["findings"] if f["type"] == ntype]


class Command(unittest.TestCase):
    def test_url_argv(self):
        cmd = testssl.build_command(URL, "url", "/tmp/x/t.json")
        self.assertEqual(cmd, [
            "/opt/testssl/testssl.sh", "--openssl", "/opt/testssl/bin/openssl.Linux.x86_64", "-p", "-s", "-S", "-U",
            "--jsonfile", "/tmp/x/t.json", "--nodns", "min", "--ip", "one", "--warnings", "batch", "--color", "0",
            "--quiet", "--disable-rating", "--connect-timeout", "10", "--openssl-timeout", "10", URL])

    def test_never_headers_starttls_phone_out_or_client_simulation(self):
        for target, ttype in ((URL, "url"), (PORT, "port")):
            cmd = testssl.build_command(target, ttype, "/tmp/t.json")
            for flag in ("-h", "--headers", "-t", "--starttls", "--phone-out", "-c", "--client-simulation", "-e",
                         "-E", "--each-cipher", "--cipher-per-proto", "--mx", "--file", "--proxy", "--ids-friendly"):
                self.assertNotIn(flag, cmd, flag)
            self.assertEqual(cmd[cmd.index("--nodns") + 1], "min")
            self.assertEqual(cmd[cmd.index("--ip") + 1], "one")

    def test_port_target(self):
        self.assertEqual(testssl.build_command(PORT, "port", "/t.json")[-1], "198.18.0.10:443")
        cmd = testssl.build_command("[2001:db8::1]:8443/tcp", "port", "/t.json")
        self.assertEqual(cmd[-2:], ["-6", "[2001:db8::1]:8443"])

    def test_refused_targets(self):
        for target, ttype in (("http://lab.northwind.example/", "url"), ("ftp://x.example/", "url"),
                              ("198.18.0.10:53/udp", "port"), ("lab.northwind.example:443/tcp", "port"),
                              ("lab.northwind.example", "subdomain"), (URL, None)):
            with self.assertRaises(ValueError, msg=target):
                testssl.build_command(target, ttype, "/t.json")

    def test_checks_narrowing_is_tests_only(self):
        self.assertEqual(testssl.split_checks(["--checks", "protocols,defaults", "--target", URL]),
                         (("protocols", "defaults"), ["--target", URL]))
        cmd = testssl.build_command(URL, "url", "/t.json", ("protocols", "defaults"))
        self.assertIn("-p", cmd)
        self.assertIn("-S", cmd)
        self.assertNotIn("-U", cmd)
        self.assertNotIn("-s", cmd)
        for bad in ("", "headers", "protocols,starttls"):
            with self.assertRaises(ValueError):
                testssl.parse_checks(bad)

    def test_tool_json(self):
        with open(os.path.join(HERE, "tool.json"), encoding="utf-8") as fh:
            spec = json.load(fh)
        self.assertEqual(spec["accepts"], ["url", "port"])
        self.assertEqual((spec["mode"], spec["external"], spec["timeoutSec"]), ("active", [], 900))
        self.assertIn("{targetType}", spec["argv"])
        self.assertNotIn("--checks", " ".join(spec["argv"]))
        for probe in ("Heartbleed", "ROBOT", "Ticketbleed", "BREACH", "one address", "no other host"):
            self.assertIn(probe, spec["contacts"])


class Parse(unittest.TestCase):
    def test_lab_url_fixture(self):
        run = parsed(fixture("raw.json"))
        self.assertEqual(run.errors, [])
        (port,) = by_type(run, "port")
        self.assertEqual((port["value"], port["parent"], port["data"]),
                         (f"{IP}:443/tcp", {"type": "ip", "value": IP}, {"service": "https"}))
        (url,) = by_type(run, "url")
        self.assertEqual((url["value"], url["relation"], url["parent"]["value"]), (URL, "serves", f"{IP}:443/tcp"))
        (cert,) = by_type(run, "certificate")
        self.assertEqual((cert["value"], cert["relation"], cert["parent"]["value"]),
                         (FP, "has_certificate", f"{IP}:443/tcp"))
        self.assertEqual(cert["data"], {
            "subject": "lab.northwind.example",
            "sans": ["lab.northwind.example", "www.northwind.example", "api.northwind.example",
                     "elsewhere.northwind.example", "*.northwind.example", "cdn.othercorp.example"],
            "issuer": "lab.northwind.example", "not_before": "2026-12-02T00:05:00Z",
            "not_after": "2029-03-06T00:05:00Z", "trusted": False, "ip": IP, "other_sans": 1,
            "san_results": {"lab.northwind.example": "scan target", "www.northwind.example": "subdomain",
                            "api.northwind.example": "subdomain", "elsewhere.northwind.example": "subdomain",
                            "*.northwind.example": "wildcard", "cdn.othercorp.example": "other domain"}})
        subs = by_type(run, "subdomain")
        self.assertEqual([f["value"] for f in subs],
                         ["www.northwind.example", "api.northwind.example", "elsewhere.northwind.example"])
        for f in subs:
            self.assertEqual((f["parent"], f["relation"], f["data"]),
                             ({"type": "domain", "value": "northwind.example"}, "has_subdomain",
                              {"source": "certificate-san", "certificate": FP}))
        self.assertEqual(by_type(run, "domain"), [])
        vulns = {f["value"]: f for f in by_type(run, "vulnerability")}
        self.assertEqual({v: f["severity"] for v, f in vulns.items()}, {
            "cipherlist_OBSOLETED": "low", "cert_chain_of_trust": "critical", "cert_extlifeSpan": "medium",
            "cert_revocation": "high", "CVE-2013-0169": "low"})
        for f in vulns.values():
            self.assertEqual((f["parent"], f["relation"]), ({"type": "url", "value": URL}, "has_vulnerability"))
            self.assertEqual(f["data"]["ip"], IP)
        self.assertEqual(vulns["CVE-2013-0169"]["data"]["id"], "LUCKY13")
        self.assertEqual(vulns["CVE-2013-0169"]["data"]["cwe"], "CWE-310")

    def test_ok_info_warn_are_not_findings(self):
        run = parsed(fixture("raw.json"))
        values = {f["value"] for f in by_type(run, "vulnerability")}
        for id_ in ("engine_problem", "SSLv3", "TLS1_3", "heartbleed", "BREACH", "cert_trust", "service"):
            self.assertNotIn(id_, values)

    def test_port_target_drops_cert_trust(self):
        run = parsed(fixture("port.json"), target=PORT, target_type="port")
        self.assertEqual(run.errors, [])
        self.assertEqual(by_type(run, "port") + by_type(run, "url") + by_type(run, "ip"), [])
        (cert,) = by_type(run, "certificate")
        self.assertEqual(cert["parent"], {"type": "port", "value": PORT})
        vulns = by_type(run, "vulnerability")
        # both trust results need a hostname: "does not match supplied URI" and "trust is via wildcard"
        self.assertFalse({"cert_trust", "cert_trust_wildcard"} & {f["value"] for f in vulns})
        self.assertEqual(len(vulns), 5)
        self.assertTrue(all(f["parent"] == {"type": "port", "value": PORT} for f in vulns))
        # on a url target, the same cert_trust HIGH would be reported
        run = parsed(fixture("port.json"), target=URL)
        self.assertLessEqual({"cert_trust", "cert_trust_wildcard"}, {f["value"] for f in by_type(run, "vulnerability")})

    def test_not_tls(self):
        run = parsed(fixture("not-tls.json"), target="198.18.0.10:8080/tcp", target_type="port",
                     errors=["exit code 245: "])
        doc = run.result()
        self.assertEqual((doc["status"], doc["findings"]), ("failed", []))
        self.assertEqual(doc["errors"], ["no TLS service on 198.18.0.10:8080"])

    def test_closed(self):
        doc = parsed(fixture("closed.json"), target="198.18.0.10:9/tcp", target_type="port",
                     errors=["exit code 246: "]).result()
        self.assertEqual((doc["status"], doc["findings"]), ("failed", []))
        self.assertEqual(len(doc["errors"]), 1)
        self.assertTrue(doc["errors"][0].startswith("can't connect to 198.18.0.10:9: closed, refused or filtered"))

    def test_no_address(self):
        doc = parsed(fixture("no-address.json"), target="https://nothere.northwind.example/").result()
        self.assertEqual((doc["status"], doc["findings"]), ("failed", []))
        self.assertIn("nothere.northwind.example did not resolve", doc["errors"][0])

    def test_two_certificates(self):
        fp2 = "ab" * 32
        items = [item("service", "HTTP")] + cert_items(FP, "1") + cert_items(fp2, "2", trusted=False)
        run = parsed(items)
        certs = {f["value"]: f["data"] for f in by_type(run, "certificate")}
        self.assertEqual(set(certs), {FP, fp2})
        self.assertTrue(certs[FP]["trusted"])
        self.assertFalse(certs[fp2]["trusted"])
        self.assertEqual(certs[FP]["sans"], ["lab.northwind.example", "*.lab.northwind.example"])
        (v,) = by_type(run, "vulnerability")
        self.assertEqual((v["value"], v["data"]["certificate"], v["data"]["id"]),
                         ("cert_chain_of_trust", fp2, "cert_chain_of_trust"))

    def test_several_cves(self):
        run = parsed([item("SWEET32", "uses 64 bit block ciphers", "LOW", cve="CVE-2016-6329 cve-2016-2183",
                           cwe="CWE-327")])
        (v,) = by_type(run, "vulnerability")
        self.assertEqual(v["value"], "CVE-2016-2183")
        self.assertEqual(v["data"]["cves"], ["CVE-2016-2183", "CVE-2016-6329"])
        self.assertEqual(v["data"]["id"], "SWEET32")

    def test_unclosed_json_from_a_timeout_is_still_read(self):
        raw = fixture("raw.json").rstrip().rstrip("]").rstrip()
        run = parsed(raw, errors=["timed out after 880s; kept the output so far"])
        self.assertEqual(run.result()["status"], "partial")
        self.assertEqual(len(by_type(run, "vulnerability")), 5)

    def test_bad_output(self):
        for raw, msg in (("", "wrote no results"), ("nope", "could not be read"), ('{"a": 1}', "not a list")):
            doc = parsed(raw).result()
            self.assertEqual(doc["status"], "failed", raw)
            self.assertIn(msg, doc["errors"][0], raw)

    def test_refused_target_keeps_one_error(self):
        doc = parsed("", target="http://lab.northwind.example/").result()
        self.assertEqual(doc["status"], "failed")
        self.assertEqual(len(doc["errors"]), 1)
        self.assertIn("https://", doc["errors"][0])


class Sans(unittest.TestCase):
    """Certificate SAN -> subdomain expansion: same registrable domain only, the rest counted or skipped."""

    def cert(self, sans, target=URL, target_type="url"):
        run = parsed([item("service", "HTTP")] + cert_items(FP, sans=sans), target=target, target_type=target_type)
        self.assertEqual(run.errors, [])
        (cert,) = by_type(run, "certificate")
        return run, cert["data"]

    def test_same_registrable_domain_becomes_subdomains(self):
        run, data = self.cert("lab.northwind.example www.northwind.example api.northwind.example")
        self.assertEqual(by_type(run, "subdomain"), [
            {"type": "subdomain", "value": name, "parent": {"type": "domain", "value": "northwind.example"},
             "relation": "has_subdomain", "data": {"source": "certificate-san", "certificate": FP}}
            for name in ("www.northwind.example", "api.northwind.example")
        ])
        self.assertEqual(data["san_results"], {"lab.northwind.example": "scan target",
                                               "www.northwind.example": "subdomain",
                                               "api.northwind.example": "subdomain"})
        self.assertNotIn("other_sans", data)

    def test_wildcard_is_skipped_not_counted(self):
        run, data = self.cert("*.northwind.example *.lab.northwind.example")
        self.assertEqual(by_type(run, "subdomain") + by_type(run, "domain"), [])
        self.assertEqual(data["san_results"], {"*.northwind.example": "wildcard",
                                               "*.lab.northwind.example": "wildcard"})
        self.assertEqual(data["sans"], ["*.northwind.example", "*.lab.northwind.example"])
        self.assertNotIn("other_sans", data)

    def test_other_registrable_domain_is_counted_not_reported(self):
        run, data = self.cert("cdn.othercorp.example othercorp.example shop.northwind.co.uk")
        self.assertEqual(by_type(run, "subdomain") + by_type(run, "domain"), [])
        self.assertEqual(data["other_sans"], 3)
        self.assertEqual(set(data["san_results"].values()), {"other domain"})

    def test_apex_is_a_top_level_domain(self):
        run, data = self.cert("northwind.example")
        self.assertEqual(by_type(run, "domain"), [
            {"type": "domain", "value": "northwind.example",
             "data": {"source": "certificate-san", "certificate": FP}}])
        self.assertEqual(by_type(run, "subdomain"), [])
        self.assertEqual(data["san_results"], {"northwind.example": "domain"})

    def test_duplicates_count_once(self):
        run, data = self.cert("WWW.northwind.example www.northwind.example. cdn.othercorp.example CDN.othercorp.example")
        self.assertEqual([f["value"] for f in by_type(run, "subdomain")], ["www.northwind.example"])
        self.assertEqual(data["other_sans"], 1)
        self.assertEqual(list(data["san_results"]), ["www.northwind.example", "cdn.othercorp.example"])

    def test_target_is_never_reported(self):
        run, data = self.cert("lab.northwind.example LAB.northwind.example.")
        self.assertEqual(by_type(run, "subdomain") + by_type(run, "domain"), [])
        self.assertEqual(data["san_results"], {"lab.northwind.example": "scan target"})

    def test_registrable_domain_comes_from_the_psl(self):
        run, _ = self.cert("www.northwind.co.uk", target="https://lab.northwind.co.uk/")
        (sub,) = by_type(run, "subdomain")
        self.assertEqual(sub["parent"], {"type": "domain", "value": "northwind.co.uk"})

    def test_port_and_ip_targets_are_not_expanded(self):
        sans = "www.northwind.example northwind.example cdn.othercorp.example"
        for target, target_type in ((PORT, "port"), (f"https://{IP}/", "url"), ("https://[2001:db8::1]/", "url")):
            with self.subTest(target=target):
                run, data = self.cert(sans, target=target, target_type=target_type)
                self.assertEqual(by_type(run, "subdomain") + by_type(run, "domain"), [])
                self.assertNotIn("san_results", data)
                self.assertNotIn("other_sans", data)
                self.assertEqual(data["sans"], sans.split())


if __name__ == "__main__":
    unittest.main()
