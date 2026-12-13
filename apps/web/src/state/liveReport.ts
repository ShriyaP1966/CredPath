import { useSyncExternalStore } from 'react';
import type { ApiRecourseResult, DecisionResponse, FieldValue } from '../api/types';

/**
 * Everything the report page shows, built only from what the API returned.
 *
 * The deployed API keeps no decision records, so a report cannot be fetched again by id. It is
 * handed from the form to the report page through this in-memory store. Nothing is written to
 * localStorage, sessionStorage or the URL, so reloading the page clears it on purpose.
 */
export interface LiveReport {
  /** The applicant values that were sent (input features only). */
  inputs: Record<string, FieldValue>;
  /** The response of POST /v1/decisions, exactly as received. */
  response: DecisionResponse;
  /** The response of POST /v1/recourse, or what POST /v1/decisions already carried; null if approved. */
  recourse: ApiRecourseResult | null;
  /** True when the decision was rejected but the recourse call failed. */
  recourseFailed: boolean;
}

let current: LiveReport | null = null;
const listeners = new Set<() => void>();

function notify(): void {
  for (const listener of listeners) {
    listener();
  }
}

export function setLiveReport(report: LiveReport): void {
  current = report;
  notify();
}

export function clearLiveReport(): void {
  current = null;
  notify();
}

export function getLiveReport(): LiveReport | null {
  return current;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The report handed over by the last successful check, or null (for example after a reload). */
export function useLiveReport(): LiveReport | null {
  return useSyncExternalStore(subscribe, getLiveReport, getLiveReport);
}
