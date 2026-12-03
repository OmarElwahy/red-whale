# amass fixture

`raw.txt` is real amass v5.1.3 output, captured on 2026-12-03 through `run.py` inside the `redwhale-tools/subdomain`
image (runner limits: read-only root, 256 MB `/tmp`, 1 GiB memory), against the bug-bounty target the team is
authorized to test. `run.py` ran `amass enum -d <domain> -timeout 3 -silent -nocolor` for its 780 s budget (it was
stopped there, as usual), then `amass subs -names -d <domain> -nocolor`; this file is what `amass subs` printed: the
first 23 lines, one name per line, the domain itself included. The run: 22 subdomains, 162 MB peak memory.

**Anonymized:** every hostname was rewritten to a fake one under `northwind.example`. This phase started a **new
mapping** (kept outside the repo; the 6C-1 one was not kept), shared with the sublist3r fixture: the same real host has
the same fake name in both, but not necessarily the same as in the older subdomain fixtures. Common labels (`www`,
`mail`, `mx1`, `ns2`, `autodiscover`, …) are kept; others are made-up words.

The real capture had no uppercase, trailing-dot, wildcard, out-of-domain or duplicate lines, so the last 7 lines are
**edited** in: an uppercase host, a trailing dot, a wildcard, a host under another domain, a name that only ends in the
domain's text (`xnorthwind.example`), an exact duplicate and a blank line.

`expected.json` is what `run.py --target northwind.example --replay fixtures/raw.txt` must produce.
