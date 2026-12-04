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
| 2 | Tool definition, generic `secrets`, two-phase run.py, template check, refusal without a key; tests with a replayed fixture | next |
| 3 | API (`prompt` on POST /jobs, prompt tools out of group runs, "unavailable" reason) + Run dialog prompt field and confirmation text | |
| 4 | Opt-in e2e against the lab (`REDWHALE_E2E_AI=1`, needs the key); docs (architecture §11/§13, tools/vuln/README.md, handoff row); manual checklist | |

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

**Open finding: phase A asks Cloudflare's public DNS for `api.projectdiscovery.io`, despite `-r`.** Only PD's API
name is looked up there (phase A has no target), but it is a second outside service. Phase B honours `-r` (only
the lab was contacted), so the existing nuclei tool is not affected. Step 2 tries to make phase A use Docker's DNS;
if nuclei can't be made to, Cloudflare DNS is listed in `external` and the confirmation text.

## Next action

Step 2: `tools/vuln/nuclei-ai/` (tool.json with `{prompt}` and `secrets`, run.py two-phase with the template check,
fixtures from the lab probe), the `secrets` and `{prompt}` support in `server/src/runner/defs.ts` and `spec.ts`;
first, find a way to keep phase A's DNS on Docker's resolver.
