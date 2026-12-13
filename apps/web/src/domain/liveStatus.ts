import type { ApiScalar } from '../api/types';
import type { LiveReport } from '../state/liveReport';
import type { CredPathStatus } from './status';

/**
 * Map the API's fields onto the five display states, using nothing but what it returned.
 * `approved_verified` is never produced: it would need a reliability result the API does not send.
 * Returns null for a rejected applicant whose recourse is unknown, so no state is claimed.
 */
export function deriveStatus(report: LiveReport): CredPathStatus | null {
  const { decision } = report.response;
  if (decision.decision === 'approved') {
    return 'approved';
  }
  if ((decision.review_reason_keys ?? []).length > 0) {
    return 'review';
  }
  if (report.recourse === null) {
    return null;
  }
  return report.recourse.status === 'no_feasible_path' ? 'rejected_no_path' : 'rejected_with_path';
}

/** Message params the API sends as fractions (0 to 1) that the locale texts show as percent. */
const FRACTION_PARAMS = new Set([
  'risk',
  'target',
  'margin',
  'min_warranty',
  'best_warranty',
  'start_margin',
]);
const PERCENT = 100;

/**
 * Params for a recourse message. The API sends risks, targets and margins as fractions; the
 * texts say "{{risk}}%", so those params are converted here. Other params pass through.
 */
export function messageParams(
  key: string,
  params: Record<string, ApiScalar> | undefined,
): Record<string, ApiScalar> {
  const out: Record<string, ApiScalar> = {};
  for (const [name, value] of Object.entries(params ?? {})) {
    out[name] =
      key.startsWith('recourse.') && FRACTION_PARAMS.has(name) && typeof value === 'number'
        ? Math.round(value * PERCENT)
        : value;
  }
  return out;
}

export function percent(fraction: number): number {
  return Math.round(fraction * PERCENT);
}
