# Graph fix 2 progress: opening a group moves the rest of the tree

Branch `phase-graphfix2`, cut from `main` (after the `phase-graphfix` merge). Started 2026-11-30. A small fix, not a
phase.

## Steps

| # | Step | Status |
|---|---|---|
| 1 | Reproduce: in Tree mode, opening a group shifts every other node sideways | done |
| 2 | Tests, fix, scratch-app check, docs (§8, §13, handoff) | done |

## Findings

**Reproduced** on a scratch copy of the app (mock DB, scratch API + Vite), in Tree mode. Opening "6 subdomains"
under `showcase.example` kept the root and the group in place, but every other existing node jumped about 1,180 px
sideways.

**Cause:** an expand re-runs the whole tree layout (ELK). The layout re-spaces every branch to fit the new subtree,
and `keepInPlace` only held one node in place: the anchor, or the node nearest the view's middle.

**Decision (user):** nothing already on the canvas moves. New nodes are laid out under their parent even where they
overlap; the analyst drags to make room. The user chose this over pushing the new rows down or nudging the
neighbours. The rule applies to every non-fit tree re-run: expand, collapse and live update.

**Fix** (`web/src/graph/modes.ts`):
- `shown` holds where every node that a landed run placed is on screen. Drops and subtree drags update it.
- `keepPlaced` keeps those nodes where they are. Each new node takes its clean-tree place, shifted the way its
  nearest placed ancestor was shifted.
- A new root keeps the clean place, with the keep-in-place shift.
- With nothing placed yet, the first run is the clean tree with the drops.
- Fit runs are unchanged: Re-layout, entering Tree, and a filter change that replaces every node.

**Tests:** `web/test/modes.test.ts`, under "Tree re-runs never move what is already on the canvas". Two of them were
red before the fix: an expand moved an existing node by 184 px. They cover:
- open
- live update and collapse
- a run that was superseded before it landed
- Re-layout

**Checked in the scratch app.** Open and close of "6 subdomains" moved nothing that was already on the canvas
(compared by node ID), and the 27 new nodes fanned out under the group. A live ingest also moved nothing.

**Full suite note:** under `pnpm test`, the server e2e suites that bring up the lab race each other when the lab
is not already up (`labUp` returns 1 in the losers). All 40 server test files pass when run one at a time
(`--no-file-parallelism`). This was there before this change and is unrelated to it.

## Next action

None. Ready for the user to check and merge.
