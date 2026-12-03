# Tool group: subdomain enumeration

One image (`redwhale-tools/subdomain:<hash>`, built with `pnpm tools:build subdomain`) with six **passive** tools.
None of them connects to the target's hosts: they ask public sources what names exist under a domain. amass also
resolves every name it finds through public DNS resolvers (as `dnsx` does in the dns group); the others resolve nothing.
From the graph: right-click a domain → **Run tool ▸** → **Run group: subdomain enumeration** (one job per tool, so a
subdomain several tools find becomes *corroborated*).

| Tool | Version | Output we parse | Contacts |
|---|---|---|---|
| `subfinder/` | v2.17.0 | JSON lines (`-oJ -cs`: every source per host) | crt.sh, AlienVault OTX, HackerTarget, Wayback, … (no API keys configured) |
| `assetfinder/` | v0.1.1 | text, one host per line (it has no JSON mode) | crt.sh, Cert Spotter, HackerTarget, ThreatCrowd, Wayback |
| `findomain/` | 10.0.1 | text (`-q`: hosts only; no JSON mode) | CertSpotter, crt.sh database, Sublist3r API, ThreatCrowd, AnubisDB, urlscan.io, ThreatMiner |
| `crtsh/` | (HTTP API) | crt.sh's JSON (`?q=%25.<domain>&output=json`), from Python, retried | crt.sh |
| `amass/` | v5.1.3 | text from `amass subs -names` (one name per line), after `amass enum` (see below; v5 has no JSON output) | crt.sh, HackerTarget, Wayback, RapidDNS, SiteDossier, DNSHistory, Bing, DuckDuckGo, Grep.app, RDAP, WHOIS, BGP.Tools, GLEIF; public DNS resolvers (Google, Cloudflare, Quad9, …) |
| `sublist3r/` | 1.0 (PyPI) | text (`-n`: no colour; no JSON mode): hostname-shaped lines only | Baidu, Yahoo, Bing, Ask, Netcraft |

Every folder has the same layout (`tool.json`, `run.py`, `fixtures/raw.*`, `fixtures/expected.json`,
`fixtures/NOTE.md`); **subfinder is the reference to copy** (see `docs/team-guide.md`). Check a folder with
`pnpm tools:check <tool>`.

The `Dockerfile` pins the base image by digest and each release by sha256. Changing a pin: update the URL and the
checksum together, then `pnpm tools:build subdomain`.

**amass (v5)** is a collection engine plus clients. `amass enum` starts the engine in the background, gives it the
domain and only shows progress; the names go into its database under `$HOME/.config/amass` (the `/tmp` tmpfs).
`run.py` runs `amass enum -d <domain> -timeout 3 -silent -nocolor` for the job's time budget (`timeoutSec` 900 minus
90 s), then `amass subs -names -d <domain> -nocolor` to read the names back. `-timeout` is only an idle limit and
the engine keeps finding small bits of work, so reaching the budget is how a run normally ends (logged, not an
error). Never `-active` (zone transfers, certificate grabs, HTTP probes, JARM), `-brute` or `-alts`. Since v4,
`-passive` is a deprecated no-op and name resolution can't be turned off; its resolvers are built in (not
`/etc/resolv.conf`, and `-tr` doesn't change them). A real run peaked at 192 MB of memory and 13 MB in `/tmp`.

**sublist3r** comes from PyPI (1.0, 2020: the only release): `sublist3r/requirements.txt` pins it and every
dependency with each wheel's sha256, installed with `pip --require-hashes --no-deps --only-binary :all:` into its own
venv `/opt/sublist3r`. Never `-b` (brute force) or `-p` (port scan). On 2026-12-03 only Netcraft returned names;
Baidu (captcha), Yahoo (connection cut), Ask (404) and Bing (its 2020 parser no longer matches the page) returned
none, and the engines left out need keys or are gone (dnsdumpster crashes). **Updating sublist3r's dependencies:**
pick the newest release of each at least two weeks old, resolve them in the image's Python (`docker run --rm
<python image> pip download "Sublist3r==<v>" --only-binary :all: -d /w`, then `sha256sum /w/*`), write every
version and hash into `requirements.txt`, rebuild, re-capture the fixture.

## Later (not in this group yet)

- **chaos** (ProjectDiscovery): needs an API key (secrets handling comes first)
- **shosubgo**: needs a Shodan API key
- **github-subdomains**: needs a GitHub token
- **ffuf** (DNS/vhost brute force): **active**, not passive; belongs in an active group behind passive-only mode
