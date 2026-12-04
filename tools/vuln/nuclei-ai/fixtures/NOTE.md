# nuclei-ai fixture

`raw.txt` is real output of a live run, captured on 2026-12-04 against the RED WHALE local lab (`pnpm lab:up`, see
`lab/README.md`). It ran inside the `redwhale-tools/vuln` image (nuclei v3.11.1) on the `redwhale-tools` network, as
user 10001 with a read-only root filesystem. The run was the phase 1 probe (`docs/phase-nuclei-ai-progress.md`),
which has the same two phases as `run.py`:

- A: `nuclei -ai "<prompt>" -duc -nc` with the analyst's ProjectDiscovery key and no target
- B: `nuclei -u https://lab.redwhale.test -t <template> -pt http -ni -dr -duc -etags dos -rl 5 …` without the key

`run.py`'s raw.txt has three sections, each starting with a `### RED WHALE nuclei-ai:` line:

1. the prompt
2. the template, with its ProjectDiscovery ID and its length in characters
3. nuclei's JSON lines

`raw_sections` wrote this one from the captured pieces (`run.py` writes the same layout).

- Prompt: "Detect an exposed Laravel .env file at /.env that contains APP_KEY or DB_PASSWORD lines".
- Template: as ProjectDiscovery returned it, unchanged. It has ID `laravel-env-file-exposure` (not nuclei's own
  `laravel-env`), `author: projectdiscovery` and `severity: high`. It sends one `GET {{BaseURL}}/.env` and has an
  `app_key` extractor. It passes `check_template`.
- nuclei's output: one line at `/.env`, with `extracted-results` `["redwhale-lab-fake-app-key"]` (the lab's fake
  `.env`; it is masked in the finding). nuclei's stderr: "Loading 1 unsigned templates", "Templates loaded for current
  scan: 1", "Scan completed … 1 matches found".

During the run, the container reached only `api.projectdiscovery.io:443` (phase A) and the lab's `172.29.250.10:443`
(phase B), plus Cloudflare DNS (1.1.1.1 and 1.0.0.1) in phase A. That DNS lookup is why `run.py` now sends phase A
through its own CONNECT proxy.

**Anonymized:** `lab.redwhale.test` → `lab.northwind.example`. The ProjectDiscovery template ID →
`RedWhaleFixture000000000001` (in the section header, `template` and `template-path`). The real ID names a template
in the analyst's ProjectDiscovery account. Nothing else was changed.
