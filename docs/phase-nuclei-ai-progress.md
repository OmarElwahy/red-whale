# nuclei-ai progress: nuclei's -ai mode as its own tool

Branch `phase-nuclei-ai`, cut from `main` (`5a57121`). Started 2026-12-03.

Goal: a tool `nuclei-ai` in the vuln group. The analyst types a prompt; ProjectDiscovery's cloud turns it into a
nuclei template; the template runs against one url; findings land in the graph like nuclei's.

Not in scope: changing the existing nuclei tool (its templates or flags), 6D chaining, storing AI templates for
reuse.

## Steps

| # | Step | Status |
|---|---|---|
| 1 | Plan + probe of `-ai` in the vuln image | done |
| 2 | Tool definition, generic `secrets`, two-phase run.py, template check, refusal without a key; tests with a replayed fixture | done |
| 3 | API (`prompt` on POST /jobs, prompt tools out of group runs, "unavailable" reason) + Run dialog prompt field and confirmation text | done |
| 4 | Opt-in e2e against the lab (`REDWHALE_E2E_AI=1`, needs the key); docs (architecture §11/§13, tools/vuln/README.md, handoff row); manual checklist | done (e2e written, not yet run live) |

## Decisions (user, 2026-12-03)

- A separate tool, mode `intrusive` (confirmation every time, active-mode scope), accepts `url`. Same image and
  pinned binary as nuclei (v3.11.1 has `-ai`).
- **Two phases.** Phase A generates the template with the key and no target. run.py checks the template. Phase B
  scans in a process whose env has no key. The template is checked before any request reaches the target, and the
  key never sits in the scanning process. A template that fails the check fails the run; it is still saved in
  raw.txt.
- **The check:** HTTP only; requests only to `{{BaseURL}}`/`{{RootURL}}` (no `@Host`, no fixed port, no literal URL
  to another host); no code/javascript/headless.
- **Flags of phase B:** nuclei's `-dr -rl 5 -duc -r <own resolvers>` and the job timeout, plus `-pt http`, `-ni`,
  `-etags dos`. `intrusive` is not excluded: the analyst asked for this template, and the confirmation says it is
  not reviewed. `-ni` keeps it to one outside service.
- **Group runs** leave out tools that take a prompt, and say why (a group run has no prompt to give).
- **Secrets:** a generic `secrets` field in tool.json: env names only, whitelisted, values from the server's env
  (`REDWHALE_PDCP_API_KEY`), passed only into that tool's container. Never in argv, jobs rows, raw output, logs or
  the repo. Unset: the tool is disabled with the reason. Later keyed tools (chaos, github-subdomains, subfinder
  provider keys) reuse it.
- **Prompt:** typed in the Run dialog; POST /jobs takes an optional `prompt` only for tools whose argv has the
  `{prompt}` placeholder (one whole item); length cap, no control characters; stored in `jobs.argv` (already JSON:
  no schema change).
- **Findings:** nuclei's parser. The template ID is the vulnerability's value (a CVE ID wins, as in nuclei);
  duplicates across runs are accepted (an AI check has no stable identity, and a hash of the prompt would merge
  checks that differ). `data` keeps `ai: true`, the prompt and the template.

## Probe (step 1)

From nuclei's source at v3.11.1 (`pkg/catalog/loader/ai_loader.go`):
- `POST https://api.projectdiscovery.io/v1/template/ai` (hard-coded), body `{"prompt": …}` only: **the target is
  not sent**. The response's `template_id` and `completion` (the YAML) are used. PD keeps the template: nuclei logs
  "Generated template available at: https://cloud.projectdiscovery.io/templates/<id>".
- The prompt is trimmed; under 5 characters or over 3000 bytes is refused.
- The template is written to `<templates dir>/pdcp/<template_id>.yaml` (0644). `template_id` comes from the server
  and goes into the path unchecked (contained here: read-only root, tmpfs /tmp).
- With no target, nuclei logs the template (debug level) and exits 0 without scanning: phase A.
- `-ai` adds the template to the loaded set; tag/type filters still apply. Unsigned code/javascript templates are
  refused regardless.

In the image (redwhale-tools/vuln, nuclei v3.11.1):
- Without `PDCP_API_KEY` nuclei stops: "To utilize the `-ai` flag, please configure your API key …".
- `/opt/nuclei-templates` is read-only, so `-ai` fails as built. `NUCLEI_TEMPLATES_DIR` alone does not move it
  (`.templates-config.json` wins). A config folder in /tmp (copies of config.yaml, reporting-config.yaml,
  .nuclei-ignore, plus a `.templates-config.json` naming `/tmp/tpl`) with `NUCLEI_CONFIG_DIR` pointing at it works.

Live probe against the lab (2026-12-04, the user's key, a throwaway script outside the repo):
- Prompt "Detect an exposed Laravel .env file at /.env that contains APP_KEY or DB_PASSWORD lines".
- Phase A exited 0, wrote `/tmp/tpl/pdcp/<27-char PD id>.yaml` and logged its path and the YAML. The template's
  own `id:` is readable (`laravel-env-file-exposure`), `author: projectdiscovery`, `severity: high`, one
  `GET {{BaseURL}}/.env` with status + regex matchers and an `app_key` extractor. It is not nuclei's own
  `laravel-env` ID, but an AI template ID can coincide with a real template's: the node then merges, and `data.ai`
  on the observation tells them apart.
- No credentials file was written under the PDCP directory.
- Phase B (no key, fresh HOME, `-pt http -ni -dr -duc -etags dos -rl 5 -r <Docker DNS>`) found it: one JSONL line,
  `template-id` `laravel-env-file-exposure`, `matched-at` `https://lab.redwhale.test/.env`, `extracted-results` the
  lab's fake key, plus `template-path` and `curl-command`. stderr: "Loading 1 unsigned templates", "Scan results
  upload to cloud is disabled", "Scan completed … 1 matches found".
- Remote addresses seen in the container: phase A `api.projectdiscovery.io:443` **and UDP 1.1.1.1:53 and
  1.0.0.1:53**; phase B the lab only (172.29.250.10:443).

**Phase A asked Cloudflare's public DNS for `api.projectdiscovery.io`, despite `-r`** (fixed in step 2). Only PD's
API name was looked up there (phase A has no target). Phase B honours `-r` (only the lab was contacted), so the
existing nuclei tool is not affected.

## Step 2 (2026-12-04)

**Phase A's DNS.** nuclei's `-ai` request honours `HTTPS_PROXY` (probed offline: it sends `CONNECT
api.projectdiscovery.io:443` and resolves nothing itself; `ALL_PROXY` and `-proxy` don't apply to it). run.py runs
a CONNECT proxy on 127.0.0.1 for phase A (`ApiProxy`). It lets through only `api.projectdiscovery.io:443`, connects
with the container's resolver, and refuses anything else (each refusal is a job error). TLS is end to end. Checked
in the image with a fake key and no network: nuclei's error is the proxy's "Bad Gateway", not a DNS failure of its
own. The step 4 e2e checks it live (only PD's API and the lab reached, no public DNS).

**Server** (`server/src/runner/`):
- `defs.ts`: `{prompt}` (at most once, a whole item, not the program, not for passive tools). `secrets`: names from
  `ALLOWED_SECRETS` (today `PDCP_API_KEY`), unique; the value comes from the server's `REDWHALE_<NAME>`.
  `takesPrompt(def)`.
- `spec.ts`: `buildArgv(def, target, prompt)` (required for a prompt tool, refused for others); `safePrompt`.
  `secretEnv(def, lookup)` gives `NAME=value` entries for the container's Env only, and throws `MissingSecret` naming
  the server variable, never a value (also for a value with a line break or NUL).
- `shared/src/tools.ts`: `promptProblem` and the 5–1000 limits (code points, after trimming; one line; no C0, DEL, C1
  or U+2028/2029; no leading "-"), for the API and the UI in step 3.
- `orchestrator.ts`: `enqueue(..., { prompt })` checks the prompt before the confirmation and before `authorize()`
  (no job, no scope log for a bad one: code `bad-prompt`, HTTP 400). A prompt tool's job row gets `argv` at enqueue:
  the template with the prompt in place and `{target}` still a placeholder. At start, `queuedPrompt` reads the
  prompt back. If the tool's argv changed since, the job fails ("queue it again"). The secrets are read at each
  start (`secrets` option, default `process.env`). If one is missing, the job fails at start with the variable's name
  and no container is made. `enqueueGroup` leaves prompt tools out (`prompt-tools-only` if nothing else is left);
  step 3 makes the API and the UI say so.
- No DB schema change (`jobs.argv` was already JSON).

**Tool** (`tools/vuln/nuclei-ai/`, in group vuln after nuclei; same image):
- `tool.json`: intrusive, accepts url, `--prompt {prompt}`, `secrets: ["PDCP_API_KEY"]`, timeoutSec 900. `external`
  is PD's cloud (gets the prompt, never the target, and keeps it). `contacts` says the template is not reviewed.
- `run.py`, `fetch`:
  - Pops `PDCP_API_KEY` from its env at import.
  - Phase A: `nuclei -ai <prompt> -duc -nc -r <ours>` with the key and `HTTPS_PROXY` in its env, at most 120 s.
  - It needs exactly one `pdcp/*.yaml`, at most 64 KiB.
  - `check_template` runs before any request reaches the target.
  - Phase B scans the checked bytes from a file of its own: `-u … -t … -pt http -etags dos -ni -dr -duc -rl 5 -c 5
    -retries 1 -timeout 10 -mt 12m -jsonl -or -ot -nc -r <ours>`. Its env has no key, no proxy and a fresh HOME.
  - Both phases use a nuclei config folder in /tmp: its `.templates-config.json` points the templates dir to /tmp, and
    its `.nuclei-ignore` (`tags: []`, `files: []`; nuclei needs valid YAML) ignores nothing.
  - The key is scrubbed from everything logged.
- `check_template` (strict, text-based; refuses what it can't vouch for):
  - Plain top-level keys, and only `id`, `info`, `http`, `variables`.
  - Outside `info`, none of these: `://`, `@Host`, a fixed port after `{{BaseURL}}/{{RootURL}}/{{Hostname}}/{{Host}}`,
    a `Host:` other than `{{Hostname}}`, interactsh/OAST, `redirects: true`/`host-redirects: true`, YAML anchors,
    aliases, tags or flow collections.
  - `path:` must be a block list whose items start with `{{BaseURL}}`/`{{RootURL}}`.
  - There must be an `http:` section.
  - `dos` tags are left to `-etags dos` (nuclei then loads nothing; nuclei's check_log reports it).
- raw.txt sections (`RAW_MARK`): the prompt; `template <PD id> <length>` and the template; nuclei's JSON lines. The
  length means a template can't end its section early and pass off forged output.
- `parse`: re-checks the template (a refused one: an error, no findings), then nuclei's own parser. Vulnerabilities
  and technologies get `ai: true`, `prompt`, `ai_template` (at most 16 KiB; raw.txt has all of it) and
  `ai_template_id`. The url nodes say `source: nuclei-ai`.
- Fixture: the step 1 lab capture, anonymized (`fixtures/NOTE.md`). `pnpm tools:check nuclei-ai` passes: 2
  findings (the `/.env` url; `laravel-env-file-exposure`, high, extracted value masked).
- Tests: `test_nuclei_ai.py`, 19 tests covering the check (23 refused cases), raw round trip and forgery, parse,
  prompt, both phases with a fake nuclei (key and proxy only in phase A), no key, and the proxy (refusals, a
  tunnel). Server: runner-spec (prompt, secrets) and orchestrator (prompt flow, missing key, group runs).
- The vuln image was rebuilt (`pnpm tools:build vuln`). In the image: the replay gives 2 findings; without the key
  the result is `failed` with the reason. Phase B's exact command and config load the template.
- Removed `tools/subdomain/amass` and `sublist3r`: ignored, empty leftovers (only `__pycache__`) of the
  phase-subtools checkout, which broke runner-docker's "inconsistent definitions" test (its temp copy hit EEXIST).

## Step 3 (2026-12-04)

API:
- `jobCreateSchema` has an optional `prompt`, checked with `promptProblem` (400 with its reason). `POST /api/jobs` passes it
  to `orchestrator.enqueue`, which checks it again (needs/refuses a prompt, before the confirmation and `authorize()`).
  `groupJobCreateSchema` is strict, so a group run with a prompt is a 400.
- `ToolInfo` has `takesPrompt` and `unavailable`. `unavailable` comes from `Orchestrator.unavailable(def)` →
  `secretProblem(def, secrets)` in `spec.ts`: "REDWHALE_PDCP_API_KEY is not set on the server: nuclei-ai needs it". It
  never says a value.
- Preflight answers 409 with that reason before Docker, the image, the confirmation and the scope (nothing stored, nothing
  logged).
- `POST /api/jobs/group` preflights only the tools that would run (a missing key on nuclei-ai doesn't block nuclei). The
  201 body has `leftOut: [{ tool, reason }]` for the prompt tools that take the node's type ("nuclei AI template needs a
  prompt: run it on its own"). With nothing else left the orchestrator answers 400 `prompt-tools-only`.
- `RunnerOptions.secrets` (app.ts) lets tests pass their own secret lookup; the default stays the server's env.

Web:
- `RunRequest` (tool) has `prompt`; `startRun` returns the whole `JobsCreatedResponse`. The notice after a group run
  names what was left out.
- Run menu: a group's hint names its left-out prompt tools; a group of only prompt tools is disabled ("Every tool here
  needs a prompt"); a tool (or a group that would run it) with `unavailable` is disabled with that reason.
- Run dialog: for a prompt tool, a Prompt field (line breaks become spaces), the live `promptProblem` reason and a
  count to 1000, and the warning: the prompt goes to ProjectDiscovery's cloud, which keeps it with the template, and
  nobody reviews the template before it runs against the target (only the automatic check). "Run active scan" stays
  disabled until the prompt is valid; it sends the trimmed prompt. A group run's dialog lists what is left out. An
  unavailable tool shows the reason and can't be run.
- A queued nuclei-ai job's argv (Jobs panel) shows the prompt and still `{target}`: the target is filled in when the job
  starts, after the scope is checked again. Left as is (it is the command that will run).

Tests: `server/test/api/jobs.test.ts` "prompt tools (nuclei-ai)" (tools list, queued with the prompt and the key only in
the container env, bad/missing/unwanted prompts, 409 without the key, group left-out); `web/test/menu.test.ts` and
`web/test/active-run-dialog.test.tsx` (prompt field, warning, unavailable, left-out, startRun body). typecheck, lint, 82
test files, 1824 passed, 2 skipped.

## Step 4 (2026-12-04)

- **e2e** `server/test/nuclei-ai.e2e.test.ts`, skipped unless `REDWHALE_E2E_AI=1` (and Docker, the vuln and lab
  images); fails at once if `REDWHALE_PDCP_API_KEY` is empty. Through the orchestrator against the lab with the
  Laravel `.env` prompt: job succeeded, raw.txt sections, scan `success` with no errors, a vulnerability under
  `/.env` with `ai: true` + prompt + template, the lab's fake APP_KEY masked in the DB, the key in no table, no job
  file. Contacts: `server/test/nuclei_ai_contacts.py`, a test-only wrapper (`python3 -I -c <wrapper> --target …`, via
  a test catalog) polls `/proc/net/*` while the real run.py runs and prints every remote address plus what
  `api.projectdiscovery.io` resolves to. Allowed: loopback (run.py's proxy, Docker's DNS at 127.0.0.11), PD's API on
  443, the lab on 443; nothing on :53 except loopback. The lab log: `/.env` fetched, nothing for the redirect's host.
  Checked offline in the image (no network, no key): the wrapper runs run.py and reports. **Not run live yet**: it
  needs the analyst's key (item 9 below).
- **Docs:** architecture §6 (GET /tools `takesPrompt`/`unavailable`, POST /jobs `prompt` + 409, /jobs/group
  `leftOut`), §11 (`{prompt}`, `secrets`, a nuclei-ai paragraph), §13 (six rows); `tools/vuln/README.md` (table row
  and a nuclei-ai section); `docs/handoff.md` (status row, key decision, open item: replace the exposed key);
  CLAUDE.md's `dev:server` line names `REDWHALE_PDCP_API_KEY`.
- **ALL TOOLS GUIDE.pdf** (2026-12-04, on request): 26 pages, was 21; 15 tools, 7 groups (7 passive, 7 active, 1
  intrusive). New sections 3.8 wafw00f, 3.13 testssl, 3.15 nuclei-ai (the 6C-7 tools were missing); INTRUSIVE mode,
  keys and prompts in section 1; `tls` group; `has_certificate`; the lab's `/waf/` and TLS details; new run-order steps
  and troubleshooting rows. The generator (ReportLab, not in the repo: Python is for tools/ only) was rewritten from
  the old PDF's text, since the earlier script was lost.

## Manual checklist

Before: the vuln image is current (`pnpm tools:build vuln` says up to date), `pnpm lab:up`. Use a **new** PD key.

1. Without the key: `pnpm dev`. Right-click a url node → Run tool: "nuclei AI template" is greyed out, its tooltip
   "REDWHALE_PDCP_API_KEY is not set on the server: nuclei-ai needs it". "Run group: Vulnerability scanning" is
   enabled; its tooltip says nuclei AI template is left out.
2. Stop the server. In that terminal set the key (it stays in that terminal only), then start again:
   `$env:REDWHALE_PDCP_API_KEY = "<your new key>"`, then `pnpm dev`.
3. Scope: include `lab.redwhale.test` and `172.29.250.10`; passive-only off. Add the url `https://lab.redwhale.test/`
   (Add node) if it isn't there.
4. Run tool → nuclei AI template: the dialog is "Run intrusive scan", lists External services: ProjectDiscovery
   cloud, shows the Prompt field and the red warning (PD keeps the prompt; nobody reviews the template).
   "Run active scan" is disabled until the prompt is valid: type `abc` (needs 5 characters), `-x test` (can't start
   with "-"), paste two lines (they become one).
5. Prompt `Detect an exposed Laravel .env file at /.env that contains APP_KEY or DB_PASSWORD lines` → Run. The job
   succeeds within a minute or two; `https://lab.redwhale.test/.env` gets a vulnerability; its side panel shows the
   data with `ai: true`, the prompt and the template.
6. Jobs → the job → raw output: three `### RED WHALE nuclei-ai:` sections (prompt, template, nuclei output). The
   command shows the prompt. Your key is in none of stdout, stderr, raw.
7. A prompt that asks for another host, e.g. `Send a GET request to https://example.com/status and match 200` → the
   job fails with "the generated template was refused before it ran …"; raw.txt keeps the template; the lab got no
   request from it.
8. Run group: Vulnerability scanning on the url → the notice says 1 job queued and nuclei AI template left out; only
   nuclei runs (cancel it if you don't want the 40-minute scan).
9. The e2e, in a terminal with the key set as in 2: `$env:REDWHALE_E2E_AI = "1"`, then
   `pnpm exec vitest run server/test/nuclei-ai.e2e.test.ts`. It prints the template, the vulnerabilities and every
   address the container reached; it passes only if those are loopback, PD's API and the lab.

## Next action

Phase done once the checklist (and the live e2e, item 9) pass. Then the user checks and merges `phase-nuclei-ai`; the
`vuln` image must be rebuilt after the merge (`pnpm tools:build vuln`).
