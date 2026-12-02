# RED WHALE local lab

A tiny web server you may point **active** tools at, so you can test them without touching anyone else's machine.
It runs in Docker on the tools network (`redwhale-tools`), next to the job containers, and is reachable **only from
them**: it publishes no ports on your machine, so you can't open it in your browser.

| Name (from a job container) | What it answers |
|---|---|
| `http://lab.redwhale.test/` | `301` to `https://elsewhere.redwhale.test/` (another host: a tool must **not** follow it) |
| `https://lab.redwhale.test/` | `200`, page title `Northwind Lab`, self-signed certificate (made when the lab image is built; SANs `lab`, `www`, `api`, `elsewhere`, `*.redwhale.test` and `cdn.othercorp.example`, 825 days; testssl turns `www`, `api` and `elsewhere` into subdomains). TLS 1.2 + 1.3 with CBC ciphers: testssl reports `cert_chain_of_trust` (critical), `cert_revocation` (high), `cert_extlifeSpan` (medium), `cipherlist_OBSOLETED` and LUCKY13 (low) |
| `https://lab.redwhale.test/…` | a small site to crawl (below) |
| `https://lab.redwhale.test/.git/config`, `/.env` | `200`, `text/plain`, **obviously fake** contents (a git config whose remote URL has a fake `user:password`; a Laravel-style `.env` with `APP_*`/`DB_*` lines): nuclei's `git-config` and `laravel-env` exposure templates fire on them. Linked from nowhere, so katana never finds them. Nothing in them is a real secret |
| `https://lab.redwhale.test/waf/` | A **fake WAF** for wafw00f: `200` normally; a query string with an attack-looking test string (encoded `<script`, `UNION SELECT`, `../etc/passwd`) gets `403` with `<h1>403 Forbidden</h1>` and "Request forbidden by administrative rules" (what wafw00f's Shadow Daemon signature matches) and `X-RedWhale-Lab-Waf: blocked`. The page names only the lab, no real vendor. Only this path: the rest of the lab has no WAF. Linked from nowhere |
| `http://lab.redwhale.test:8080/` | `200`, plain text `redwhale lab 8080` (a port only a port scanner like naabu finds; httpx probes 80/443) |
| all three | `Server: nginx/1.30.6` and `X-Powered-By: PHP/8.3.12` (something for tech detection to find) |
| `lab.redwhale.test:22` (TCP) | the banner `SSH-2.0-OpenSSH_9.6p1`, then the connection closes (for nmap's service detection) |

### The crawl site (for katana)

`https://lab.redwhale.test/` links to a few pages; `lab/site/` holds them all:

| Path | Linked from | What it is for |
|---|---|---|
| `/products.html`, `/about.html` | the home page | pages one link away |
| `/item.html?id=1` | `products.html` | two links away |
| `/deep.html` | `item.html` | three links away |
| `/static/app.js`, `/static/site.css` | the home page (`script`, `link`) | a script and a stylesheet |
| `/api/v1/orders` | named only inside `app.js` | JavaScript parsing (`200`, JSON) |
| `/files/brochure.pdf` | `about.html` | a PDF (crawled, not filtered) |
| `/static/logo.png` | the home page (`img`) | `404`; never requested (images are filtered) |
| `/robots.txt`, `/sitemap.xml` | nothing (the sitemap alone lists `/contact.html`) | known files; katana is run without `-kf` (see `tools/urls/README.md`), so it requests none of the three |
| `http://lab.redwhale.test/` | the home page | the `301` above: requested, never followed |
| `https://elsewhere.redwhale.test/partners.html` | the home page | another host: never requested |

Port 22 is **not a real SSH server**: nginx only sends that one line (its `stream` `return`) and hangs up. There is
no key exchange, no login and nothing behind it; it exists so `nmap -sV` has a service to name.

So the lab listens on TCP **22, 80, 443 and 8080** (`pnpm lab:status` lists them), on the tools network only.

The lab's address is fixed: `172.29.250.10` (host `.10` of the tools subnet, `172.29.250.0/24` by default). Job
containers get addresses from the upper half of the subnet only, so they never take it. `elsewhere.redwhale.test`
is the same container under a second name: if a tool followed the redirect, the lab's log would show it.

## Use it (PowerShell)

Docker Desktop must be running. From the repo root:

```powershell
pnpm lab:up
```

The first run builds the image (it downloads the pinned nginx image). `lab:up` is safe to run again: an up-to-date
lab is left alone, an old one is replaced.

`lab:up` **never changes your scope**. It prints the two rules to add; add them in the Scope panel (or with the API):

```text
include  domain  lab.redwhale.test
include  ip      172.29.250.10
```

Active tools also need **passive-only turned off** (Scope panel). Then, in the graph, add the node yourself (canvas
right-click ▸ Add node ▸ subdomain `lab.redwhale.test`), right-click it ▸ Run tool ▸ httpx, read the confirmation and
click **Run active scan**.

Check it, or stop it:

```powershell
pnpm lab:status
pnpm lab:down
```

`lab:down` removes the container. The image and the `redwhale-tools` network stay (job containers use the network).
Your scope rules stay too: remove them in the Scope panel if you like.

See what the lab received (one line per request, with the `Host` asked for):

```powershell
docker logs redwhale-lab
```

## If the subnet clashes

If another Docker network or a VPN already uses `172.29.250.0/24`, `lab:up` (and every tool run) says so. Pick a
free range, set it for the server and the lab commands, and restart the server:

```powershell
$env:REDWHALE_NET_SUBNET = "172.30.250.0/24"
docker network rm redwhale-tools
pnpm lab:up
```

The lab is then at `172.30.250.10`; `lab:up` prints the scope rules for the new address. Set the same variable in the
terminal where you run `pnpm dev`.

## Files

- `Dockerfile`: nginx alpine pinned by digest; the certificate is generated at build time (no key in the repo).
- `nginx.conf`: the three web servers above (with content types, `/api/v1/orders`, the fake `/.git/config` and `/.env`, and the fake WAF on `/waf/`), logging `host=<Host>` for every request, and the port-22 banner
  (logged as `ssh <address> ...`).
- `site/`: the pages (the crawl site above).

The image is tagged `redwhale-lab:<hash of these files>` (`LAB_FILES` in `lab.ts`), so editing one makes `lab:up` rebuild it. The
container is labelled `redwhale.lab`, runs as nginx's own user with a read-only filesystem and no capabilities, and
is created by `server/src/runner/lab.ts` (through the same Docker client as the tool runner).
