// Tool runs (docs/architecture.md §11): what the API and the UI share about tools and jobs.

/** How hard a tool touches its target. Scope checks `passive` as passive and the other two as active. */
export const TOOL_MODES = ['passive', 'active', 'intrusive'] as const;
export type ToolMode = (typeof TOOL_MODES)[number];

/** The scope mode a tool's runs are authorized under. */
export function scopeModeFor(mode: ToolMode): 'passive' | 'active' {
  return mode === 'passive' ? 'passive' : 'active';
}

export const JOB_STATUSES = ['queued', 'running', 'succeeded', 'failed', 'cancelled', 'refused'] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

/** A job in one of these never changes again. */
export const FINISHED_JOB_STATUSES: readonly JobStatus[] = ['succeeded', 'failed', 'cancelled', 'refused'];

/** Who queued a job: the analyst (`manual`) or the takeover watch's scheduler (`auto`, TW-2). */
export const JOB_TRIGGERS = ['manual', 'auto'] as const;
export type JobTrigger = (typeof JOB_TRIGGERS)[number];

/** An analyst's prompt for a tool that takes one (nuclei-ai): its length after trimming, in characters. */
export const PROMPT_MIN_LENGTH = 5;
export const PROMPT_MAX_LENGTH = 1000;

/**
 * Why a prompt can't be used, or null. It becomes one argv item, so: one line, no control characters (C0, DEL, C1,
 * the Unicode line and paragraph separators) and no leading "-" (the script would read it as an option). Checked
 * after trimming; the trimmed prompt is what runs.
 */
export function promptProblem(prompt: string): string | null {
  const p = prompt.trim();
  const length = Array.from(p).length; // code points, as Python counts them (run.py checks again)
  if (length < PROMPT_MIN_LENGTH) return `the prompt needs at least ${String(PROMPT_MIN_LENGTH)} characters`;
  if (length > PROMPT_MAX_LENGTH) return `the prompt can have at most ${String(PROMPT_MAX_LENGTH)} characters`;
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/.test(p)) return 'the prompt must be one line without control characters';
  if (p.startsWith('-')) return 'the prompt can not start with "-"';
  return null;
}

/** The passive takeover check (TW-1); the Takeover watch and its scheduler (TW-2) read and queue it by this name. */
export const TAKEOVER_TOOL = 'takeover-check';
