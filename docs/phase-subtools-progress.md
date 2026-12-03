# Phase subtools progress: amass + sublist3r in the subdomain group (finishing PR #2)

Branch `phase-subtools`, cut from `main` (not from the unmerged `phase-san`) with Farah's PR #2 commit (`36f44fb`,
"Add amass and sublist3r subdomain tools") kept as the first commit; ours go on top. PR #2 is closed by the user.
`phase-san` also edits `docs/architecture.md` §11/§13 and `docs/handoff.md`: whichever merges second needs a small doc
merge. Nothing in `tools/lib` changed, so only the `subdomain` image needs a rebuild.

## Steps

1. Dockerfile pins + flags verified in the image: done (committed with 2 and 3: without the fixtures the repo's
   tool checks fail, so steps 1–3 are one green commit)
2. amass parser, fixture, tests: done
3. sublist3r fixture, tests: done
4. Docs (tools/subdomain/README, team-guide, architecture §11/§13, handoff) + this file: done

## Decisions

- **amass v5.1.3** (2026-10-25), the newest release at least two weeks old, sha256 from `amass_checksums.txt`.
  v4.0+ always resolves the names it finds (A, AAAA, CNAME, NS, MX, SRV, TXT): `-passive` is a deprecated no-op,
  `-exclude` is parsed but unused, the resolvers are built in (Google, Cloudflare, Quad9, …; `-tr` and
  `/etc/resolv.conf` are ignored). v3.23.3 (2023) was the last real `-passive`; the user chose the newest instead
  ("I don't mind if it is active"). It stays **`passive`**: without `-active` it never connects to the target's hosts
  (HTTP probes, JARM, zone transfers and certificate grabs are all `-active`-only, checked in the v5.1.3 source), which
  is the project's line (dnsx resolves and is passive). Never `-active`, `-brute`, `-alts`.
- **amass runs as two commands** (`main(fetch=…)`): `amass enum -d <d> -timeout 3 -silent -nocolor` starts the engine
  (a background `amass engine` process) and only shows progress; `amass subs -names -d <d> -nocolor` then prints the
  names, one per line (v5 has no JSON output). `-timeout` is an idle limit, not a total, and the engine keeps finding
  small bits of work, so `run.py` stops enum at the job's budget (`timeout − 60 s for subs − 30 s spare`, at least
  60 s) and logs it: not an error. enum failing (non-zero exit) is an error, but what it stored is still read. The
  database goes under `$HOME/.config/amass` = `/tmp` (tmpfs). Subdomains only: `subs -ip`/ASN data not used.
  `external`: its keyless sources (crt.sh, HackerTarget, Wayback, RapidDNS, SiteDossier, DNSHistory, Bing, DuckDuckGo,
  Grep.app, RDAP, WHOIS, BGP.Tools, GLEIF) and the public resolvers.
- **Container limits hold:** two real runs peaked at 192 MB and 162 MB (limit 1 GiB), with 13 MB in `/tmp` (256 MB).
  End-to-end through `run.py` with the runner's limits: 13 minutes, enum stopped at 780 s, success, 22 subdomains.
  The image grew from 256 MB to 338 MB (the amass binary is 52 MB).
- **sublist3r 1.0** (PyPI, 2020: the only release; the wheel's `sublist3r.py` checked by hand: `-e` comma-separated
  engines, unknown names skipped; `-n` no colour; brute force only with `-b`), `requirements.txt` with every wheel's
  sha256 (dnspython 2.9.2, the newest at least two weeks old; the requests stack = wafw00f's pins), own venv
  `/opt/sublist3r`. Called by absolute path. Version from the package metadata (`1.0` in the result).
- **sublist3r engines** `baidu,yahoo,bing,ask,netcraft` (user added netcraft). On 2026-12-03 against the target: Baidu
  serves a captcha page, Yahoo cuts the TLS connection, Ask answers 404, Bing answers but sublist3r's 2020 parser no
  longer matches its page; Netcraft returned 2 names. Its other keyless engines: google, virustotal, threatcrowd, ssl
  and passivedns returned nothing; dnsdumpster crashes (`IndexError`).
- **Fixtures:** captured against the authorized target (the domain in local memory), raw captures in the session
  scratchpad only. The 6C-1 `mapping.json` was gone with its scratchpad, so this phase started a **new mapping**, kept
  outside the repo with the anonymizer (`anon.py`, which refuses unmapped uncommon labels and any trace of the real
  domain). Both fixtures share it; fake names need not match the older subdomain fixtures (said in each `NOTE.md`).
- Tests that listed the subdomain group's four tools now list six (`runner-docker`, `api/jobs`); the "unlisted
  tool.json" catalog test now uses a made-up `chaos` folder (amass is real now).

## Manual check (PowerShell, from the repo root)

1. `git switch phase-subtools`, then `pnpm install`.
2. `pnpm tools:build subdomain`: the log shows pip installing exactly the 7 pinned wheels into `/opt/sublist3r` and
   `ok amass (… bytes)` from fetch_release. `pnpm tools:check --all`: `✓ all 16 passed`.
3. `docker run --rm redwhale-tools/subdomain:<tag> amass -version` prints `v5.1.3` (the tag is in step 2's last line).
4. `pnpm dev`, open http://127.0.0.1:5173. Right-click a **domain** ▸ Run tool lists **amass** and **Sublist3r** under
   subdomain enumeration, both passive (no confirmation dialog).
5. Use a domain in scope that you are authorized to test. Right-click it ▸ Run tool ▸ **Run group: subdomain
   enumeration**: six jobs; Jobs tab shows at most 2 running at once.
6. **Sublist3r** finishes within a minute: scan success (or success with no findings if Netcraft knows nothing about
   the domain); its observation's command is `/opt/sublist3r/bin/sublist3r -d <domain> -e
   baidu,yahoo,bing,ask,netcraft -n`, tool version `1.0`.
7. **amass** runs about 13 minutes (its budget; that's normal), then succeeds. Its command shows both parts
   (`amass enum … ; amass subs -names …`); its job log has "amass enum stopped after 780s (its time budget)"; its
   subdomains hang off the domain; names other tools also found turn **corroborated**.
8. Docker Desktop ▸ the amass container while it runs: memory stays far below 1 GiB.

## Next action

Manual check above (user). Then merge (user), close PR #2.
