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
2. SAN unit tests (kept, wildcard, other domain, apex, duplicate, target skipped, port / IP target) + `san_results`.
3. Lab certificate with SANs (lab, www, api, `*.redwhale.test`, `cdn.othercorp.example`) + new real testssl fixtures.
4. Certificate side panel: SANs "on graph" (clickable) or "skipped" with the reason; web-dom test.
5. Docs: tools/tls/README, architecture §11/§13, handoff, manual checklist below.

## Next action

Step 2: in `tools/tls/testssl/test_testssl.py`, unit tests for `expand_sans`; add `san_results` and the IP guard in
`run.py`.
