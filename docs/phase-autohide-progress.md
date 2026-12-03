# Phase autohide progress: automatic takeover checks hidden from the Jobs tab

Branch `phase-autohide`, from `main` (independent of the unmerged `phase-san` and `phase-subtools`). Checkpoint
method: each step ends green (`pnpm typecheck` + `pnpm test`), then this file, a commit `autohide step N: <what>`
and a push. Never merged to main by Claude.

Scope: the automatic passive takeover checks (TW-2) keep running exactly as before (scheduler, cap, manual-first
order, setting), but no longer clutter the Jobs tab. Manual runs of every tool, takeover-check included, stay visible.
No DB schema change.

## Steps

| # | Step | State |
|---|---|---|
| 1 | API `trigger` filter + split runner counts; Jobs tab toggle + manual-only counts; docs; tests | done |

## Decisions (user, from the plan questions, 2026-12-03)

- **API filter, not exclusion.** `GET /api/jobs?trigger=manual|auto`; no filter = both (as before), so scripts and
  tests that list everything are unchanged. `GET /api/jobs/:id` still serves any job (the Takeover watch's failures,
  provenance links to raw output).
- **Findable behind a toggle.** Jobs tab header: "show automatic checks", off by default, kept in the panel's state
  only (back off when the tab is reopened). Ticked, the list asks for both triggers and the `auto` badge shows as
  before. The Takeover watch still shows "checking…" and "last check failed: <reason>".
- **Counts are the analyst's.** `/runner/status`: `running`/`queued` = manual jobs; new `autoRunning`/`autoQueued`.
  The header chip's numbers and the "Jobs (N)" tab label use the manual counts; the chip's tooltip adds the automatic
  ones and says `maxConcurrent` is shared.
- **`job.updated` unchanged** for auto jobs: the Takeover watch refreshes on it, and the scheduler's refill listens to
  it on the server. The Jobs list refetches on it too (cheap; its query is under the runner's key).

## Manual checklist (on `pnpm dev`, a workspace with in-scope subdomains, Docker up, `dns` image built)

1. Scope panel ▸ "Auto takeover checks" on. Header ▸ **Jobs**: no `auto` rows; the count and "Jobs (N)" show only
   your own runs. If you have none: "You have not run a tool yet. Tick “show automatic checks” …".
2. Hover the Docker chip while auto checks run: "Your runs: 0 running, 0 queued; automatic takeover checks: R running,
   Q queued (at most 2 at once in all)". The chip shows no number for them.
3. Tick **show automatic checks**: the auto jobs appear with their `auto` badge, Raw output works on them. Untick:
   they go again.
4. Run any tool by hand (e.g. Takeover check on a subdomain): it appears in the list at once, live, and the chip
   counts it.
5. Takeover watch tab: rows still show "checking…" while their auto check runs and change status when it finishes.
6. Upload a file with a new subdomain: an auto check is queued for it (the chip's tooltip count goes up) and the Jobs
   list stays unchanged.

## Manual check results (Claude Code, 2026-12-03, in the browser)

Run on a scratch workspace (`pnpm mock:large -- --subdomains 40`, its 4 scope rules), API on 127.0.0.1:4101 and a
scratch Vite on 5174 (the user's `pnpm dev` untouched), Docker 29.9.3, every image built. All six steps pass:

1. On start the scheduler queued 12 auto checks; Jobs tab: "Jobs (0)", the empty-state hint, the header tab label
   plain "Jobs".
2. Chip: "Docker" with no number; tooltip "Your runs: 0 running, 0 queued; automatic takeover checks: 2 running,
   10 queued (at most 2 at once in all)".
3. Ticked: "Jobs (28)", 2 pages, every row with the `auto` badge; Raw output of auto job 12 opened (command, partial
   reason, raw.txt). Unticked: back to "Jobs (0)".
4. dnsx by hand on the domain: listed at once as queued, chip "(0+1)", tab "Jobs (1)"; it then succeeded ("nothing
   new") live.
5. and 6. A new subdomain uploaded (`POST /api/ingest`): an auto check was queued for it; its watch row went "checking…
   not checked" → "unknown" (the check's partial result) without a reload, the tooltip showed "automatic takeover
   checks: 1 running" meanwhile, and the Jobs list and its label stayed at the one manual job.

Seen in passing, not from this change: at the browser pane's 800 px width the Jobs table's Target and Started headers
overlap.

## Next action

Step 1 is done, pushed and checked in the browser. The user merges `phase-autohide` into main.
