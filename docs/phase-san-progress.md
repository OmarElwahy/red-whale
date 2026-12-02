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
5. Docs: tools/tls/README, architecture §11/§13, handoff, manual checklist below.

## Next action

Step 5: docs: `tools/tls/README.md` (SAN expansion, `san_results`, port-target drops), architecture §11/§13 (bundled
data path, decision-log row), handoff (status row), and a manual checklist in this file.
