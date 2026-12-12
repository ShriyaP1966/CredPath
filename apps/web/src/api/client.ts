import { apiUrl } from '../config/env';
import type {
  AuditVerifyResponse,
  DecisionListItem,
  DecisionReport,
  EvidenceResponse,
  FairnessResponse,
  FieldValue,
  SampleApplicant,
  SchemaResponse,
  VersionResponse,
} from './types';

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit & { apiKey?: string } = {},
): Promise<T> {
  const { apiKey, headers, ...rest } = options;
  const mergedHeaders = new Headers(headers);
  if (!mergedHeaders.has('Content-Type') && rest.body !== undefined) {
    mergedHeaders.set('Content-Type', 'application/json');
  }
  if (apiKey && apiKey.trim() !== '') {
    mergedHeaders.set('X-API-Key', apiKey.trim());
  }

  const response = await fetch(apiUrl(path), {
    ...rest,
    headers: mergedHeaders,
  });

  if (!response.ok) {
    throw new ApiError(`API error ${response.status} for ${path}`, response.status);
  }

  return (await response.json()) as T;
}

export const credPathApi = {
  getSchema: () => requestJson<SchemaResponse>('/v1/schema'),

  getSamples: () => requestJson<SampleApplicant[]>('/v1/samples'),

  createDecision: (inputs: Record<string, FieldValue>) =>
    requestJson<DecisionReport>('/v1/decisions', {
      method: 'POST',
      body: JSON.stringify({ inputs }),
    }),

  getDecision: (id: string, apiKey?: string) =>
    requestJson<DecisionReport>(`/v1/decisions/${encodeURIComponent(id)}`, { apiKey }),

  whatIfDecision: (id: string, overrides: Record<string, FieldValue>) =>
    requestJson<DecisionReport>(`/v1/decisions/${encodeURIComponent(id)}/what-if`, {
      method: 'POST',
      body: JSON.stringify({ overrides }),
    }),

  requestReview: (id: string, note?: string) =>
    requestJson<DecisionReport>(`/v1/decisions/${encodeURIComponent(id)}/review`, {
      method: 'POST',
      body: JSON.stringify({ note: note ?? '' }),
    }),

  listDecisions: (apiKey?: string) => requestJson<DecisionListItem[]>('/v1/decisions', { apiKey }),

  getFairness: (apiKey?: string) => requestJson<FairnessResponse>('/v1/fairness', { apiKey }),

  verifyAudit: (apiKey?: string) =>
    requestJson<AuditVerifyResponse>('/v1/audit/verify', {
      method: 'POST',
      apiKey,
    }),

  getEvidence: () => requestJson<EvidenceResponse>('/v1/metrics/evidence'),

  getVersion: () => requestJson<VersionResponse>('/version'),
};
