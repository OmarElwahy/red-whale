// End to end with real Docker and ProjectDiscovery's cloud (docs/architecture.md §11, docs/phase-nuclei-ai-progress.md):
// nuclei-ai through the orchestrator against the local lab, with the analyst's key. Opt-in: REDWHALE_E2E_AI=1 and
// REDWHALE_PDCP_API_KEY set (it sends the prompt below to api.projectdiscovery.io, which keeps it with the generated
// template). Also needs Docker and both images (pnpm tools:build vuln; pnpm lab:up builds the lab image).
//
// What it proves: the job runs and ingests with the AI data; the key reaches no row, file or log; and the container
// reached only loopback (run.py's proxy, Docker's DNS), api.projectdiscovery.io:443 and the lab's :443. No public DNS.
// The contacts come from server/test/nuclei_ai_contacts.py, a test-only wrapper that polls the container's sockets
// while the real run.py runs.
import { randomUUID } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { nodeId } from '@redwhale/shared';
import { afterAll, beforeAll, describe, expect, test } from 'vitest';
import { ingestDocument } from '../src/ingest/ingest';
import { Catalog, loadCatalog } from '../src/runner/catalog';
import { DockerRuntime } from '../src/runner/docker';
import { ingestFinish, jobDir } from '../src/runner/finish';
import { LABEL_LAB, LAB_HOST, LAB_REDIRECT_HOST, labDown, labImage, labIp, labUp, type LabIo } from '../src/runner/lab';
import { toolsNetwork } from '../src/runner/network';
import { Orchestrator } from '../src/runner/orchestrator';
import { LABEL_WORKSPACE } from '../src/runner/spec';
import { addRule, setSettings } from '../src/scope/store';
import { baseDoc, freshDb, tempDir } from './helpers';
import { labLogSince, logMark } from './lab-log';

const AI = process.env.REDWHALE_E2E_AI === '1';
const KEY = process.env.REDWHALE_PDCP_API_KEY?.trim() ?? '';
const runtime = new DockerRuntime();
const catalog = loadCatalog();
const network = toolsNetwork();
const ready =
  AI &&
  (await runtime.ping()).ok &&
  (await runtime.inspectImage(catalog.imageRef('vuln')).catch(() => null)) !== null &&
  (await runtime.inspectImage(labImage().ref).catch(() => null)) !== null;
const WORKSPACE = `e2e${randomUUID().replaceAll('-', '')}`;
const quiet: LabIo = { out: () => undefined, err: () => undefined };
const HOME = `https://${LAB_HOST}/`;
const ENV_URL = `https://${LAB_HOST}/.env`;
const PROMPT = 'Detect an exposed Laravel .env file at /.env that contains APP_KEY or DB_PASSWORD lines';
const FAKE_APP_KEY = 'redwhale-lab-fake-app-key'; // the lab's fake /.env
const MARK = 'REDWHALE-E2E-CONTACTS ';

/** The repo catalog with nuclei-ai's run.py started through the contacts wrapper (same arguments after it). */
function withContacts(base: Catalog): Catalog {
  const wrapper = readFileSync(join(import.meta.dirname, 'nuclei_ai_contacts.py'), 'utf8');
  return new Catalog(
    base.groups.map((g) =>
      g.def.name !== 'vuln'
        ? g
        : {
            ...g,
            tools: g.tools.map((t) => {
              if (t.name !== 'nuclei-ai') return t;
              const at = t.argv.indexOf('/opt/redwhale/vuln/nuclei-ai/run.py');
              expect(at).toBe(2);
              return { ...t, argv: [...t.argv.slice(0, at), '-c', wrapper, ...t.argv.slice(at + 1)] };
            }),
          },
    ),
  );
}

/** Everything under a directory, as text (to look for the key). */
function allText(dir: string): string {
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((e) => e.isFile())
    .map((e) => readFileSync(join(e.parentPath, e.name), 'utf8'))
    .join('\n');
}

let wasUp = false;

beforeAll(async () => {
  if (!ready) return;
  wasUp = (await runtime.listByLabel(LABEL_LAB)).containers.some((c) => c.state === 'running');
  expect(await labUp(runtime, network, quiet)).toBe(0);
});

afterAll(async () => {
  if (!ready) return;
  const left = await runtime.listByLabel(LABEL_WORKSPACE, WORKSPACE);
  for (const c of left.containers) await runtime.removeContainer(c.id);
  for (const v of left.volumes) await runtime.removeVolume(v.name);
  if (!wasUp) await labDown(runtime, quiet);
});

describe.skipIf(!ready)('nuclei-ai against the local lab (real Docker, ProjectDiscovery cloud; REDWHALE_E2E_AI=1)', () => {
  test('generates, checks and runs a template; AI data in the graph; the key nowhere; only PD and the lab contacted', async () => {
    expect(KEY, 'set REDWHALE_PDCP_API_KEY (your ProjectDiscovery key) for this test').not.toBe('');
    const db = freshDb();
    db.$client.prepare('UPDATE runner_state SET workspace_id = ?').run(WORKSPACE);
    ingestDocument(db, baseDoc({ target: LAB_HOST, command: 'manual seed', findings: [{ type: 'url', value: HOME }] }));
    addRule(db, { kind: 'domain', value: LAB_HOST, action: 'include' });
    addRule(db, { kind: 'ip', value: labIp(network), action: 'include' });
    setSettings(db, { passiveOnly: false });
    const jobsDir = join(tempDir(), 'jobs');
    const orch = new Orchestrator({ db, runtime, catalog: withContacts(catalog), network, finish: ingestFinish({ db, jobsDir }) });
    const target = nodeId('url', HOME);
    expect(orch.enqueue('nuclei-ai', target, { confirmActive: true })).toMatchObject({ ok: false, code: 'bad-prompt' });

    const since = logMark();
    expect(orch.enqueue('nuclei-ai', target, { confirmActive: true, prompt: PROMPT })).toMatchObject({
      ok: true,
      jobs: [{ tool: 'nuclei-ai', mode: 'intrusive', status: 'queued' }],
    });
    await orch.idle();
    const job = orch.get(1);
    const dir = jobDir(jobsDir, 1);
    const stderr = readFileSync(join(dir, 'stderr.txt'), 'utf8');
    const raw = readFileSync(join(dir, 'raw.txt'), 'utf8');
    console.log(`[nuclei-ai e2e] job ${job?.status ?? '?'}: ${job?.error ?? 'no error'}\n--- raw.txt ---\n${raw}`);
    expect(job, job?.error ?? stderr).toMatchObject({ status: 'succeeded', exitCode: 0 });
    expect(job?.argv).toEqual(expect.arrayContaining(['--target', HOME, '--prompt', PROMPT]));

    // raw.txt: the prompt, the generated template, nuclei's output
    expect(raw).toContain(`### RED WHALE nuclei-ai: prompt\n${PROMPT}\n`);
    expect(raw).toMatch(/### RED WHALE nuclei-ai: template \S+ \d+\n/);
    expect(raw).toContain('{{BaseURL}}');

    // the graph: a vulnerability under /.env, with the AI data
    const scan = db.$client.prepare("SELECT status, errors, command FROM scans WHERE tool = 'nuclei-ai'").get() as {
      status: string;
      errors: string;
      command: string;
    };
    expect(scan).toMatchObject({ status: 'success', errors: '[]' });
    const vulns = db.$client
      .prepare(
        "SELECT n.value, o.data FROM nodes n JOIN observations o ON o.node_id = n.id JOIN edges e ON e.target_id = n.id WHERE n.type = 'vulnerability' AND o.tool = 'nuclei-ai' AND e.source_id = ? AND e.relation = 'has_vulnerability'",
      )
      .all(nodeId('url', ENV_URL)) as { value: string; data: string }[];
    expect(vulns.length, 'a vulnerability under /.env').toBeGreaterThan(0);
    const data = JSON.parse(vulns[0]?.data ?? '{}') as Record<string, unknown>;
    expect(data).toMatchObject({ ai: true, prompt: PROMPT, ai_template: expect.stringContaining('{{BaseURL}}') as unknown });
    console.log(`[nuclei-ai e2e] vulnerabilities under /.env: ${vulns.map((v) => v.value).join(', ')}`);

    // the key: nowhere in the database, the job's files, or the job row. The lab's fake APP_KEY is masked in the DB.
    const dump = (db.$client.prepare("SELECT group_concat(coalesce(data, ''), '\n') AS t FROM observations").get() as { t: string }).t;
    expect(dump).not.toContain(FAKE_APP_KEY);
    for (const [where, text] of [
      ['observations', dump],
      ['scans', JSON.stringify(db.$client.prepare('SELECT * FROM scans').all())],
      ['jobs', JSON.stringify(db.$client.prepare('SELECT * FROM jobs').all())],
      ['job files', allText(dir)],
    ] as const) {
      expect(text.includes(KEY), `the key in ${where}`).toBe(false);
    }

    // the contacts: loopback (run.py's proxy, Docker's DNS at 127.0.0.11), PD's API on 443, the lab on 443. Nothing else
    const line = stderr.split('\n').find((l) => l.startsWith(MARK));
    expect(line, 'the contacts wrapper reported').toBeDefined();
    const contacts = JSON.parse((line ?? '').slice(MARK.length)) as { remotes: string[]; api: string[] };
    console.log(`[nuclei-ai e2e] remotes ${JSON.stringify(contacts.remotes)}; api.projectdiscovery.io = ${JSON.stringify(contacts.api)}`);
    expect(contacts.api.length).toBeGreaterThan(0);
    const allowed = (remote: string) => {
      const sep = remote.lastIndexOf(':');
      const host = remote.slice(0, sep);
      const port = remote.slice(sep + 1);
      if (host.startsWith('127.') || host === '[0000:0000:0000:0000:0000:0000:0000:0001]') return true;
      return port === '443' && (host === labIp(network) || contacts.api.includes(host));
    };
    expect(contacts.remotes.filter((r) => !allowed(r))).toEqual([]);
    expect(contacts.remotes.filter((r) => r.endsWith(':53') && !r.startsWith('127.'))).toEqual([]);
    expect(contacts.remotes).toContain(`${labIp(network)}:443`);
    expect(contacts.remotes.some((r) => contacts.api.some((a) => r === `${a}:443`))).toBe(true);

    // the lab saw only its own name, and never the redirect's host
    const log = (await labLogSince(runtime, since)).filter((l) => l.startsWith('host='));
    expect(log.filter((l) => l.startsWith(`host=${LAB_REDIRECT_HOST} `))).toEqual([]);
    expect(log.some((l) => l.includes('"GET /.env '))).toBe(true);
    expect(await runtime.listByLabel(LABEL_WORKSPACE, WORKSPACE)).toEqual({ containers: [], volumes: [] });
  }, 600_000);
});
