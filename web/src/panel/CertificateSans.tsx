// A certificate's SANs in the side panel (tools/tls/README.md: certificate → subdomain expansion). testssl records
// what became of each SAN in data.san_results; the ones it reported link to their node (or say it's gone), the
// others say why they were skipped. A certificate without san_results (a port target, or another tool) lists its
// SANs plainly.
import { nodeId } from '@redwhale/shared';
import { z } from 'zod';
import { ApiError } from '@/api/client';
import { useNodeDetail } from '@/api/hooks';
import { Section } from './SidePanel';

export const SAN_RESULTS = ['subdomain', 'domain', 'wildcard', 'other domain', 'scan target'] as const;
const sanResultsSchema = z.record(z.string(), z.enum(SAN_RESULTS));
const sansSchema = z.array(z.string());

type SanResult = (typeof SAN_RESULTS)[number];

const SKIPPED: Record<Exclude<SanResult, 'subdomain' | 'domain'>, string> = {
  wildcard: 'skipped: a wildcard names no host',
  'other domain': 'skipped: another registrable domain',
  'scan target': 'skipped: the scan target itself',
};

/** The data keys this section shows, so the Data section can leave them out. */
export const SAN_KEYS = ['sans', 'san_results'] as const;

/** Whether a certificate's data has anything for this section. */
export function hasSans(data: Record<string, unknown>): boolean {
  return sanResultsSchema.safeParse(data.san_results).success || sansSchema.safeParse(data.sans).success;
}

function OnGraph({ name, type, onPick }: { name: string; type: 'subdomain' | 'domain'; onPick?: (id: string) => void }) {
  const id = nodeId(type, name);
  const detail = useNodeDetail(id);
  const gone = detail.error instanceof ApiError && detail.error.status === 404;
  return (
    <li className="flex items-baseline justify-between gap-2">
      {detail.data && onPick ? (
        <button
          type="button"
          className="hover:text-foreground text-left font-mono break-all underline decoration-dotted underline-offset-2"
          title={`Select this ${type}`}
          onClick={() => {
            onPick(id);
          }}
        >
          {name}
        </button>
      ) : (
        <span className="font-mono break-all">{name}</span>
      )}
      <span className="text-muted-foreground shrink-0">
        {detail.data ? `on graph (${type})` : gone ? 'not on graph (deleted)' : detail.error ? "couldn't check" : 'checking…'}
      </span>
    </li>
  );
}

export function CertificateSans({ data, onPickNode }: { data: Record<string, unknown>; onPickNode?: (id: string) => void }) {
  const results = sanResultsSchema.safeParse(data.san_results);
  if (results.success) {
    const entries = Object.entries(results.data);
    return (
      <Section title={`SANs (${String(entries.length)})`}>
        <ul aria-label="Certificate SANs" className="flex flex-col gap-1 text-xs">
          {entries.map(([name, result]) =>
            result === 'subdomain' || result === 'domain' ? (
              <OnGraph key={name} name={name} type={result} onPick={onPickNode} />
            ) : (
              <li key={name} className="flex items-baseline justify-between gap-2">
                <span className="text-muted-foreground font-mono break-all">{name}</span>
                <span className="text-muted-foreground shrink-0">{SKIPPED[result]}</span>
              </li>
            ),
          )}
        </ul>
      </Section>
    );
  }
  const sans = sansSchema.safeParse(data.sans);
  if (!sans.success) return null;
  return (
    <Section title={`SANs (${String(sans.data.length)})`}>
      <ul aria-label="Certificate SANs" className="flex flex-col gap-1 text-xs">
        {sans.data.map((name) => (
          <li key={name} className="font-mono break-all">
            {name}
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground/70 text-[10px]">Not expanded into subdomains (a port target, or another tool).</p>
    </Section>
  );
}
