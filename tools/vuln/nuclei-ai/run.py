#!/usr/bin/env python3
"""
nuclei -ai -> RED WHALE contract v1 (docs/contract.md). INTRUSIVE: an AI-generated template, not reviewed by anyone,
sends requests to the target.

    python run.py --target https://lab.northwind.example/ --out out/ --replay fixtures/raw.txt
    python run.py --target <a URL you may scan> --prompt "<what to check>" --out out/      (needs PDCP_API_KEY)

Two phases (docs/phase-nuclei-ai-progress.md):
  A  generate: `nuclei -ai <prompt>` with NO target. The only process that gets PDCP_API_KEY. ProjectDiscovery's
     cloud (api.projectdiscovery.io) gets the prompt (never the target) and returns a template, which nuclei writes
     to <templates dir>/pdcp/<PD id>.yaml (a templates dir in /tmp: the image's is read-only). nuclei resolves names
     with public resolvers (1.1.1.1) whatever -r says, so phase A goes through a CONNECT proxy run here, on
     loopback: it lets through only api.projectdiscovery.io:443, resolved with the container's own resolver, and
     refuses anything else (a refusal is an error). TLS is end to end: the proxy never sees the key or the prompt.
  check: check_template, before any request reaches the target. A template that fails it is never run; the job
     fails, and raw.txt keeps the template.
  B  scan: `nuclei -t <that file> -u <target>` in a process whose env has no key and no proxy, with nuclei's own
     limits: HTTP only, no out-of-band callbacks (-ni), no redirects (-dr), no update check (-duc), at most 5
     requests a second, our resolvers (-r), and -etags dos. `intrusive` is not excluded: the analyst asked for it.

raw.txt: the prompt, the template and nuclei's JSON lines, in three sections (RAW_MARK). Findings: nuclei's parser
(../nuclei/run.py), so they land like nuclei's; each vulnerability/technology also gets data.ai = true, the prompt,
the template and its ProjectDiscovery ID.
"""

import glob
import importlib.util
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "lib"))
from redwhale_tool import canonical_url, log, main, resolvers  # noqa: E402


def _load_nuclei():
    """nuclei's run.py (its parser, scan_url and check_log), loaded under its own name: both scripts are run.py."""
    spec = importlib.util.spec_from_file_location("redwhale_nuclei_run", HERE.parent / "nuclei" / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


nuclei = _load_nuclei()

TOOL = "nuclei-ai"
NUCLEI = "/usr/local/bin/nuclei"
VERSION_COMMAND = [NUCLEI, "-version"]
KEY_ENV = "PDCP_API_KEY"
# Popped at start: no child process inherits it; phase A gets it explicitly.
API_KEY = os.environ.pop(KEY_ENV, "").strip()
API_HOST, API_PORT = "api.projectdiscovery.io", 443
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")

PROMPT_MIN, PROMPT_MAX = 5, 1000  # = shared/src/tools.ts (the server checks first; this is the second check)
GENERATE_TIMEOUT = 120
MAX_TIME = "12m"  # phase B's -mt: generation (<= 2 min) + 12 min stays inside the script's 870 s (timeoutSec 900)
MAX_TEMPLATE_BYTES = 64 * 1024
MAX_DATA_TEMPLATE = 16 * 1024  # how much of the template each finding's data keeps (raw.txt keeps all of it)
PD_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
RAW_MARK = "### RED WHALE nuclei-ai: "

# ---------------------------------------------------------------- the prompt


def prompt_problem(prompt):
    p = prompt.strip()
    if len(p) < PROMPT_MIN:
        return f"the prompt needs at least {PROMPT_MIN} characters"
    if len(p) > PROMPT_MAX:
        return f"the prompt can have at most {PROMPT_MAX} characters"
    if re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", p):
        return "the prompt must be one line without control characters"
    if p.startswith("-"):
        return 'the prompt can not start with "-"'
    return None


def split_prompt(argv):
    """(prompt or None, the other arguments): --prompt X or --prompt=X, at most once."""
    prompt, rest, i = None, [], 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--prompt" or arg.startswith("--prompt="):
            if prompt is not None:
                raise ValueError("--prompt given twice")
            if "=" in arg:
                prompt, i = arg.split("=", 1)[1], i + 1
            elif i + 1 < len(argv):
                prompt, i = argv[i + 1], i + 2
            else:
                raise ValueError("--prompt needs a value")
            continue
        rest.append(arg)
        i += 1
    return prompt, rest


# ---------------------------------------------------------------- the template check

ALLOWED_TOP = ("id", "info", "http", "variables")
TOP_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(\s|$)")
YAML_TRICK = re.compile(r"^(?:-\s+|[A-Za-z0-9_-]+\s*:\s+)(?:[&*!]|\[|\{(?!\{))")
FIXED_PORT = re.compile(r"\{\{\s*(?:BaseURL|RootURL|Hostname|Host)\s*\}\}\s*:\s*\d")
HOST_HEADER = re.compile(r"^\s*host\s*:\s*(.*?)\s*$", re.IGNORECASE)
REDIRECTS = re.compile(r"^\s*(?:host-)?redirects\s*:\s*true\b", re.IGNORECASE)
PATH_START = ("{{BaseURL}}", "{{RootURL}}")


def check_template(text):
    """
    Problems that keep the generated template from running ([] = it may run). A text check, strict on purpose: a
    template it can't vouch for is refused, never guessed at (the analyst can ask again). The rules:
      - plain top-level keys, only id, info, http and variables: no dns/tcp/ssl/websocket/whois/file/code/
        javascript/headless/flow/workflows, nor `requests:` (the old name of http:)
      - outside info: no literal URL ("://"), no @Host, no fixed port ({{Hostname}}:8080), no Host header other
        than {{Hostname}}, no interactsh/OAST, no `redirects: true`, no YAML anchors, aliases, tags or flow
        collections (they could hide a value from these checks); every `path:` item starts with {{BaseURL}} or
        {{RootURL}}
    """
    problems = []
    if len(text.encode("utf-8")) > MAX_TEMPLATE_BYTES:
        return [f"it is larger than {MAX_TEMPLATE_BYTES // 1024} KiB"]
    section, path_indent, seen_http = None, None, False
    for n, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" \t"))
        if indent == 0:
            path_indent = None
            m = TOP_KEY.match(line)
            if not m:
                problems.append(f"line {n}: not a plain top-level key")
                section = None
                continue
            section = m.group(1)
            if section not in ALLOWED_TOP:
                problems.append(f"line {n}: top-level '{section}' (only {', '.join(ALLOWED_TOP)})")
            elif section == "http":
                seen_http = True
                if line.split(":", 1)[1].strip():
                    problems.append(f"line {n}: http must be a block list")
            continue
        if section in ("id", "info"):
            continue  # metadata: its references are URLs, and it sends nothing
        # A path: list's items are indented more than path:, or as much with "- " (both are YAML).
        if path_indent is not None and not (indent > path_indent or (indent == path_indent and stripped.startswith("- "))):
            path_indent = None
        if "://" in line:
            problems.append(f"line {n}: a literal URL (requests go only to {{{{BaseURL}}}} or {{{{RootURL}}}})")
        if "@host" in line.lower():
            problems.append(f"line {n}: @Host (a request to another host)")
        if FIXED_PORT.search(line):
            problems.append(f"line {n}: a fixed port")
        if re.search(r"interactsh|oast", line, re.IGNORECASE):
            problems.append(f"line {n}: an out-of-band (interactsh/OAST) callback")
        if REDIRECTS.match(line):
            problems.append(f"line {n}: follows redirects")
        if YAML_TRICK.match(stripped):
            problems.append(f"line {n}: a YAML anchor, alias, tag or flow collection")
        host = HOST_HEADER.match(line)
        if host and host.group(1).strip("'\"") != "{{Hostname}}":
            problems.append(f"line {n}: a Host header other than {{{{Hostname}}}}")
        if re.match(r"^path\s*:", stripped):
            if stripped.split(":", 1)[1].strip():
                problems.append(f"line {n}: path must be a block list")
            path_indent = indent
            continue
        if path_indent is not None and stripped.startswith("- "):
            item = stripped[2:].strip().strip("'\"")
            if not item.startswith(PATH_START):
                problems.append(f"line {n}: a path that doesn't start with {{{{BaseURL}}}} or {{{{RootURL}}}}")
    if not seen_http:
        problems.append("no http: section (only HTTP templates run)")
    return problems


# ---------------------------------------------------------------- phase A's proxy


class ApiProxy:
    """
    An HTTP CONNECT proxy on 127.0.0.1 (a free port) for phase A. Lets through only API_HOST:API_PORT, connecting
    with socket.create_connection (the container's resolver, never a public one); anything else gets 403 and is
    recorded in .refused. The tunnel is TLS end to end: nothing of it is read here.
    """

    def __init__(self, allowed=(API_HOST, API_PORT), connect=socket.create_connection):
        self.allowed = allowed
        self.connect = connect
        self.refused, self.errors, self.tunnels = [], [], []
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(8)
        self.port = self.server.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._stop = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self._stop:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _handle(self, client):
        client.settimeout(30)
        try:
            head = b""
            while b"\r\n\r\n" not in head and len(head) < 8192:
                chunk = client.recv(1024)
                if not chunk:
                    break
                head += chunk
            first = head.split(b"\r\n", 1)[0].decode("latin-1")[:200]
            parts = first.split()
            host, _, port = parts[1].rpartition(":") if len(parts) == 3 else ("", "", "")
            if len(parts) != 3 or parts[0] != "CONNECT" or (host.lower(), port) != (self.allowed[0], str(self.allowed[1])):
                self.refused.append(first or "(nothing)")
                client.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                return
            try:
                upstream = self.connect((self.allowed[0], self.allowed[1]), 30)
            except OSError as e:
                self.errors.append(f"{self.allowed[0]}:{self.allowed[1]}: {e}")
                client.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
                return
            self.tunnels.append(f"{self.allowed[0]}:{self.allowed[1]}")
            client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            client.settimeout(GENERATE_TIMEOUT)
            upstream.settimeout(GENERATE_TIMEOUT)
            other = threading.Thread(target=_pipe, args=(upstream, client), daemon=True)
            other.start()
            _pipe(client, upstream)
            other.join(GENERATE_TIMEOUT)
            upstream.close()
        except OSError as e:
            self.errors.append(str(e)[:200])
        finally:
            client.close()

    def close(self):
        self._stop = True
        self.server.close()


def _pipe(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


# ---------------------------------------------------------------- running both phases


def scrub(text):
    return text.replace(API_KEY, "<PDCP_API_KEY>") if API_KEY and text else text


def clean_env(home):
    """The image's env without the key or any proxy, with its own HOME (nuclei keeps .pdcp and a cache there)."""
    os.makedirs(home, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k != KEY_ENV and k not in PROXY_VARS}
    env["HOME"] = home
    return env


def nuclei_config(base):
    """A nuclei config folder in /tmp whose templates dir is /tmp too (the image's is read-only and -ai writes its
    template there; NUCLEI_TEMPLATES_DIR alone doesn't move it). A .nuclei-ignore that ignores nothing (nuclei
    logs an error without one), unlike nuclei's: only -etags dos applies."""
    cfg, tpl = os.path.join(base, "config"), os.path.join(base, "templates")
    os.makedirs(cfg)
    os.makedirs(tpl)
    for name in ("config.yaml", "reporting-config.yaml"):
        open(os.path.join(cfg, name), "w").close()
    with open(os.path.join(cfg, ".nuclei-ignore"), "w", encoding="utf-8") as fh:
        fh.write("tags: []\nfiles: []\n")  # nuclei needs valid YAML here
    with open(os.path.join(cfg, ".templates-config.json"), "w", encoding="utf-8") as fh:
        fh.write('{"nuclei-templates-directory":"%s"}' % tpl)
    return {"NUCLEI_CONFIG_DIR": cfg, "NUCLEI_TEMPLATES_DIR": tpl}, tpl


def generate_command(prompt, resolver_file):
    # -ai <prompt>, no -u: nuclei generates, logs, exits 0 without scanning. -r is there too, though -ai's request
    # ignores it (the proxy is what keeps its lookup off public resolvers).
    return [NUCLEI, "-ai", prompt, "-duc", "-nc", "-r", resolver_file]


def scan_command(target, template, resolver_file):
    return [NUCLEI, "-u", nuclei.scan_url(target), "-t", template, "-pt", "http", "-etags", "dos",
            "-ni", "-dr", "-duc", "-rl", "5", "-c", "5", "-retries", "1", "-timeout", "10", "-mt", MAX_TIME,
            "-jsonl", "-or", "-ot", "-nc", "-r", resolver_file]


def raw_sections(prompt, pd_id=None, template=None, output=None):
    """raw.txt: the prompt (one line), the template with its length in characters (so a template that contains
    a section mark can't end its own section early and pass off text as nuclei's output), then nuclei's output."""
    parts = [f"{RAW_MARK}prompt\n{prompt}\n"]
    if template is not None:
        if not template.endswith("\n"):
            template += "\n"
        parts.append(f"{RAW_MARK}template {pd_id or 'unknown'} {len(template)}\n{template}")
        if output is not None:
            parts.append(f"{RAW_MARK}nuclei output\n{output}")
    return "".join(parts)


def split_raw(raw):
    """(prompt, PD id, template, nuclei output) from raw.txt; None for a section that isn't there."""
    prompt = pd_id = template = output = None
    head = f"{RAW_MARK}prompt\n"
    if not raw.startswith(head):
        return prompt, pd_id, template, output
    prompt, _, rest = raw[len(head):].partition("\n")
    m = re.match(re.escape(RAW_MARK) + r"template (\S+) (\d+)\n", rest)
    if not m:
        return prompt, pd_id, template, output
    end = m.end() + int(m.group(2))
    pd_id, template, rest = m.group(1), rest[m.end():end], rest[end:]
    out_mark = f"{RAW_MARK}nuclei output\n"
    if rest.startswith(out_mark):
        output = rest[len(out_mark):]
    return prompt, pd_id, template, output


def fetch(target, run, timeout, prompt=None):
    started = time.monotonic()
    if canonical_url(target) is None:
        run.error(f"nuclei-ai scans an http(s) URL, not '{target}'")
        return ""
    if prompt is None or prompt_problem(prompt):
        run.error(f"--prompt: {prompt_problem(prompt) if prompt is not None else 'required'}")
        return ""
    prompt = prompt.strip()
    run.command = f"{TOOL} {target} (prompt in raw.txt)"
    if not API_KEY:
        run.error(f"{KEY_ENV} is not set in the container: the server passes it from REDWHALE_{KEY_ENV}")
        return raw_sections(prompt)

    base = tempfile.mkdtemp(prefix="redwhale-nuclei-ai-")
    nuclei_env, tpl = nuclei_config(base)
    resolver_file = os.path.join(base, "resolvers.txt")
    with open(resolver_file, "w", encoding="utf-8") as fh:
        fh.write("\n".join(resolvers()) + "\n")

    # ---- phase A: generate (the key, the proxy, no target)
    proxy = ApiProxy()
    env = {**clean_env(os.path.join(base, "home-generate")), **nuclei_env,
           KEY_ENV: API_KEY, "HTTPS_PROXY": proxy.url, "https_proxy": proxy.url}
    gen = generate_command(prompt, resolver_file)
    log(f"[run] {' '.join(gen[:2])} <prompt> {' '.join(gen[3:])}  (generates the template; no target)")
    try:
        proc = subprocess.run(gen, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=min(GENERATE_TIMEOUT, max(10, timeout - 30)), stdin=subprocess.DEVNULL)
        code, err = proc.returncode, scrub(proc.stderr)
    except subprocess.TimeoutExpired:
        code, err = None, "(timed out)"
    finally:
        proxy.close()
    del env
    log(err.rstrip()[-4000:])
    for refused in proxy.refused:
        run.error(f"generating the template tried to reach something other than {API_HOST}: {scrub(refused)!r} (refused)")
    for problem in proxy.errors:
        run.error(f"could not reach {API_HOST}: {scrub(problem)}")
    if code != 0:
        fatal = [line for line in err.splitlines() if "FTL" in line] or err.strip().splitlines()[-1:]
        run.error(f"nuclei could not generate a template (exit {code}): {(fatal[-1] if fatal else '')[:300]}")

    files = sorted(glob.glob(os.path.join(tpl, "pdcp", "*.yaml")))
    if len(files) != 1:
        if code == 0:
            run.error(f"nuclei generated {len(files)} templates, not 1")
        shutil.rmtree(base, ignore_errors=True)
        return raw_sections(prompt)
    pd_id = Path(files[0]).stem
    with open(files[0], encoding="utf-8", errors="replace") as fh:
        template = fh.read(MAX_TEMPLATE_BYTES + 1)
    if not PD_ID.match(pd_id):
        pd_id = "unknown"

    # ---- the check (parse() reports its problems; here it only decides whether phase B runs)
    if check_template(template) or run.errors:
        shutil.rmtree(base, ignore_errors=True)
        return raw_sections(prompt, pd_id, template)

    # ---- phase B: scan (no key, no proxy)
    scan_template = os.path.join(base, "scan.yaml")
    with open(scan_template, "w", encoding="utf-8") as fh:
        fh.write(template)  # the checked bytes, so nothing changes the file between the check and the scan
    env = {**clean_env(os.path.join(base, "home-scan")), **nuclei_env}
    remaining = int(timeout - (time.monotonic() - started)) - 5
    out = run_scan(run, scan_command(target, scan_template, resolver_file), env, max(30, remaining))
    run.command = f"{TOOL} {target} (prompt in raw.txt): {' '.join(scan_command(target, '<template>', '<resolvers>'))}"
    shutil.rmtree(base, ignore_errors=True)
    return raw_sections(prompt, pd_id, template, out)


def run_scan(run, cmd, env, timeout):
    """Phase B, like ToolRun.run_command but with its own env. Sets run.stderr for nuclei's check_log."""
    log(f"[run] {' '.join(cmd)}")
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        run.error(f"the scan timed out after {timeout}s; kept the output so far")
        err, out = e.stderr or "", e.stdout or ""
        run.stderr = err.decode("utf-8", "replace") if isinstance(err, bytes) else err
        return out.decode("utf-8", "replace") if isinstance(out, bytes) else out
    except OSError as e:
        run.error(str(e))
        return ""
    run.stderr = proc.stderr
    if proc.stderr.strip():
        log(proc.stderr.rstrip()[-4000:])
    if proc.returncode != 0:
        run.error(f"exit code {proc.returncode}: {proc.stderr.strip()[-300:]}")
    return proc.stdout


# ---------------------------------------------------------------- parsing


def parse(raw, run, target):
    prompt, pd_id, template, output = split_raw(raw)
    if template is None:
        if not run.errors:
            run.error("no generated template in the output")
        return
    problems = check_template(template)
    if problems:
        run.error(f"the generated template was refused before it ran ({len(problems)} problem(s)): "
                  + "; ".join(problems[:5]))
        return
    if output is None:
        if not run.errors:
            run.error("the template was not run")
        return
    nuclei.parse(output, run, target)
    ai = {"ai": True, "prompt": prompt or "", "ai_template": template[:MAX_DATA_TEMPLATE],
          "ai_template_id": pd_id or "unknown"}
    for finding in run._findings.values():  # noqa: SLF001 (redwhale_tool has no public way; a lib change rebuilds every image)
        if finding["type"] in ("vulnerability", "technology"):
            finding["data"] = {**finding.get("data", {}), **ai}
        elif finding["type"] == "url" and finding.get("data", {}).get("source") == "nuclei":
            finding["data"]["source"] = TOOL


def cli(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        prompt, rest = split_prompt(argv)
    except ValueError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    return main(TOOL, parse, fetch=lambda t, run, timeout: fetch(t, run, timeout, prompt),
                version_command=VERSION_COMMAND, needs_resolvers=True, argv=rest)


if __name__ == "__main__":
    sys.exit(cli())
