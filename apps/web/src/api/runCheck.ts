import { credPathApi } from './client';
import type { FieldValue } from './types';
import type { LiveReport } from '../state/liveReport';

/**
 * The one flow behind Apply and the demo samples.
 *
 * POST /v1/decisions first; only a rejected applicant gets POST /v1/recourse (the API answers
 * 409 for an approved one). If the decision already carries recourse it is reused. A failed
 * recourse call does not lose the decision: the report is still built and says recourse is
 * unavailable. A failed decision call throws, so the caller can show its error.
 */
export async function runCheck(inputs: Record<string, FieldValue>): Promise<LiveReport> {
  const response = await credPathApi.postDecision(inputs);
  let recourse = response.recourse ?? null;
  let recourseFailed = false;

  if (response.decision.decision === 'rejected' && recourse === null) {
    try {
      recourse = await credPathApi.postRecourse(inputs);
    } catch {
      recourseFailed = true;
    }
  }

  return { inputs, response, recourse, recourseFailed };
}
