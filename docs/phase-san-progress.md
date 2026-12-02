# phase-san progress: certificate SAN → subdomain expansion (testssl)

Finishes Mohamed Anany's PR #1 (his commit `94421c8` kept as is, ours on top). Branch `phase-san`, cut from `main`.

## Decisions

- The bundled PSL and RDAP bootstrap moved from `tools/dns/data/` to `tools/lib/data/`: one copy, in every group's
  build context (the tls build couldn't reach `dns/`). **Every group's image tag changed** (lib/ is hashed into each
  context): run `pnpm tools:build` (all groups) after pulling this branch, or the UI blocks runs as outdated.
- testssl finds the PSL relative to its script (like takeover-check), so host replays and unit tests work.
- SAN rules kept as in the PR: same registrable domain only, wildcards skipped, other domains counted in
  `other_sans`, the target never reported, apex → `domain`, url targets only. Unused `run` parameter dropped.
- The certificate's data records each SAN's outcome in `san_results` (`subdomain` | `domain` | `wildcard` |
  `other domain` | `scan target`); the side panel reads it instead of re-deriving the rules. A url target whose host is
  an IP gets no expansion (nothing to compare against, like a port target).

## Steps

1. ✅ PSL + RDAP bootstrap moved to `tools/lib/data/` (refresh script, its README, `.gitignore`, `.gitattributes`,
   dns/tls Dockerfiles, takeover-check `DATA_DIR`, psl.py docstring, test paths); testssl's `PSL_PATH` relative.
   `pnpm tools:build` (all groups), `pnpm tools:check --all`, `pnpm test` green.
   Note: the lab e2e files race when the lab is down before `pnpm test` (each one starts and stops it); run
   `pnpm lab:up` first. Pre-existing, not from this branch.
2. ✅ `Sans` tests in `test_testssl.py` (kept, wildcard, other domain, apex, duplicate, target skipped, PSL
   registrable `co.uk`, port / IPv4 / IPv6 url targets not expanded); `san_results` in the certificate's data and the
   IP guard in `run.py`; expected.json regenerated with `--update` (adds `san_results` only); tls image rebuilt.
3. ✅ Lab certificate SANs: lab, www, api, elsewhere, `*.redwhale.test`, `cdn.othercorp.example`. `elsewhere` stays
   on it: it is the lab's redirect host, served over HTTPS with this same certificate. `raw.json` and `port.json`
   captured again in the tls image (anonymized as before; `cdn.othercorp.example` needs none); expected.json from
   `--update` (www, api, elsewhere become subdomains). The new port capture showed `cert_trust_wildcard` LOW
   ("trust is via wildcard") on a port target, where there is no hostname: run.py now drops it there like
   `cert_trust` (kept for url targets). testssl e2e checks the SAN expansion through ingest. Lab and tls images rebuilt.
   Flaky once in a full run, passes alone and on rerun: `runner-docker.test.ts` "the image tag follows the scripts"
   (copies tools/ while parallel Python tests write `__pycache__`; not from this branch).
4. ✅ Certificate side panel (`web/src/panel/CertificateSans.tsx`): a "SANs" section from `data.san_results`. A
   reported SAN computes its node ID (`nodeId(type, name)`) and asks `GET /api/nodes/:id`: on the graph → a link that
   selects it (`onPickNode`, the same pick as the edge panel's ends); 404 → "not on graph (deleted)". Skipped SANs
   give the reason. No `san_results` → plain SAN list ("not expanded"). The Data section leaves out `sans` and
   `san_results` there. `useNodeDetail` no longer retries a 404. Tests in `web/test/panel.test.tsx`.
   `runner-docker.test.ts`: the two tests that copy tools/ get a 30 s timeout (0.3 s alone, past 5 s under the full
   suite; not the bundled data's hashing, measured). Still flaky in full runs, not from this branch: katana e2e counts
   every `GET / 301` in the lab log, including other e2e files' requests at the same time.
5. ✅ Docs: `tools/tls/README.md` (expansion rules, `other_sans`, `san_results`, port-target drops), `tools/dns/README.md`,
   architecture §11 (tls summary, bundled data path) and §13 (three rows), handoff (status, table row, key decision,
   open items), `lab/README.md`. Checked in the rebuilt images: dns finds `lib/data/` (PSL + bootstrap) at
   takeover-check's new `DATA_DIR`, tls finds the PSL at testssl's `PSL_PATH`.

## Manual checklist (yours)

PowerShell, from the repo root. Docker Desktop running.

1. `git switch phase-san`, then `pnpm tools:build`: all seven groups build new tags (bundled data moved into lib/).
2. `pnpm lab:down`, then `pnpm lab:up`: it rebuilds the lab image (new certificate).
3. `pnpm tools:check --all`: all 14 pass, including testssl and takeover-check.
4. `pnpm test` (with the lab up, see the note in step 1): green.
5. `pnpm dev`. Scope panel: include domain `lab.redwhale.test` and ip `172.29.250.10`; passive-only off.
6. Add or select the url `https://lab.redwhale.test/` and run testssl (confirm the active run). When it finishes:
   - the graph has domain `redwhale.test` with subdomains `www`, `api` and `elsewhere` (`has_subdomain`); no node for
     `*.redwhale.test`, `cdn.othercorp.example` or `othercorp.example`;
   - the three subdomains are out of scope (scope rules aren't changed by the expansion);
   - a subdomain's provenance shows testssl with data `source: certificate-san` and the certificate's fingerprint.
7. Select the certificate node: a "SANs (6)" section. `www`, `api`, `elsewhere` say "on graph (subdomain)" and
   selecting one jumps to it (also when it is inside a collapsed group); `lab` "skipped: the scan target itself",
   the wildcard "skipped: a wildcard names no host", `cdn.othercorp.example` "skipped: another registrable domain".
   The Data section shows `other_sans` 1 and no `sans` / `san_results` rows.
8. Delete `api.redwhale.test` (context menu → Delete), select the certificate again: `api` says
   "not on graph (deleted)" at once, with no link.
9. Run testssl on the port `172.29.250.10:443/tcp`: no `cert_trust` or `cert_trust_wildcard` vulnerability under
   the port, and no new domain or subdomain nodes.
10. A takeover check on any subdomain still runs (passive; it reads the bundled data from its new place). Only on a
    target you're authorized to test, or skip: the image check in step 5 above covers the path.
11. `pnpm tools:refresh-data` (optional, downloads): writes `tools/lib/data/` and its README; `git status` shows
    changes only there. Then `git checkout tools/lib/data` if you don't want the refresh.

## Next action

All five steps done; the manual checklist above is yours. Then merge `phase-san` (yours) and close PR #1.
