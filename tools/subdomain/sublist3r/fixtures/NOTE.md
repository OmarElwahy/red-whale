# sublist3r fixture

`raw.txt` is real Sublist3r 1.0 output, captured on 2026-12-03 with the exact command the script runs
(`/opt/sublist3r/bin/sublist3r -d <domain> -e baidu,yahoo,bing,ask,netcraft -n`, inside the `redwhale-tools/subdomain`
image, through `run.py`), against the bug-bounty target the team is authorized to test. Only Netcraft returned names
(2); Baidu, Yahoo, Bing and Ask returned none (see `run.py`). The banner, progress and total lines are as sublist3r
wrote them.

**Anonymized:** every hostname was rewritten to a fake one under `northwind.example`. This phase started a **new
mapping** (kept outside the repo; the 6C-1 one was not kept), shared with the amass fixture: the same real host has the
same fake name in both, but not necessarily the same as in the older subdomain fixtures. Both names here are common
labels (`www`, `www2`), kept as they are.

The real capture had no uppercase, wildcard, apex, duplicate or out-of-domain lines, so the last 6 lines are **edited**
in, in sublist3r's output format: an uppercase host, a wildcard, the apex, an exact duplicate, a host under another
domain and a name that only ends in the domain's text (`xnorthwind.example`).

`expected.json` is what `run.py --target northwind.example --replay fixtures/raw.txt` must produce.
