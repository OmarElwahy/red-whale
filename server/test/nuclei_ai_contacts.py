"""
Test-only wrapper for server/test/nuclei-ai.e2e.test.ts, run as `python3 -I -c <this file> --target ... --prompt ...`
inside redwhale-tools/vuln. It starts a thread that polls /proc/net/{tcp,tcp6,udp,udp6} (this container's network
namespace, so nuclei's sockets and run.py's proxy's too), then runs the real run.py as __main__ with the same
arguments. At the end it prints one stderr line:

    REDWHALE-E2E-CONTACTS {"remotes": ["1.2.3.4:443", ...], "api": ["5.6.7.8", ...]}

`remotes`: every remote address:port seen. `api`: what api.projectdiscovery.io resolves to now (through Docker's
DNS, like run.py's proxy). It never reads or prints the environment (run.py pops the key at import).
"""
import json
import runpy
import socket
import sys
import threading
import time

RUN_PY = "/opt/redwhale/vuln/nuclei-ai/run.py"
seen = set()
stop = threading.Event()


def ipv4(h):
    return ".".join(str(int(h[i:i + 2], 16)) for i in (6, 4, 2, 0))


def ipv6(h):
    words = [h[i:i + 8] for i in range(0, 32, 8)]
    raw = "".join(w[6:8] + w[4:6] + w[2:4] + w[0:2] for w in words)
    return "[" + ":".join(raw[i:i + 4] for i in range(0, 32, 4)) + "]"


def poll():
    while not stop.is_set():
        for proto in ("tcp", "tcp6", "udp", "udp6"):
            try:
                with open(f"/proc/net/{proto}") as fh:
                    lines = fh.readlines()[1:]
            except OSError:
                continue
            for line in lines:
                parts = line.split()
                if len(parts) < 3:
                    continue
                addr, port = parts[2].split(":")
                if int(addr, 16) == 0 or int(port, 16) == 0:
                    continue
                seen.add(f"{ipv4(addr) if len(addr) == 8 else ipv6(addr)}:{int(port, 16)}")
        time.sleep(0.005)


def report():
    stop.set()
    try:
        api = sorted({a[4][0] for a in socket.getaddrinfo("api.projectdiscovery.io", 443, type=socket.SOCK_STREAM)})
    except OSError:
        api = []
    print("REDWHALE-E2E-CONTACTS " + json.dumps({"remotes": sorted(seen), "api": api}), file=sys.stderr, flush=True)


threading.Thread(target=poll, daemon=True).start()
sys.argv = [RUN_PY, *sys.argv[1:]]
try:
    runpy.run_path(RUN_PY, run_name="__main__")
finally:
    report()
