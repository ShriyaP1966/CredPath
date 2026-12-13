import { apiUrl } from '../config/env';
import type {
  ApiRecourseResult,
  AuditVerifyResponse,
  DecisionListItem,
  DecisionResponse,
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

  /** POST /v1/decisions: the flat applicant body in, `{decision, explanation, recourse}` out. */
  postDecision: (inputs: Record<string, FieldValue>) =>
    requestJson<DecisionResponse>('/v1/decisions', {
      method: 'POST',
      body: JSON.stringify(inputs),
    }),

  /** POST /v1/recourse: paths to approval with warranty. Answers 409 for an approved applicant. */
  postRecourse: (inputs: Record<string, FieldValue>) =>
    requestJson<ApiRecourseResult>('/v1/recourse', {
      method: 'POST',
      body: JSON.stringify(inputs),
    }),

  getDecision: (id: string, apiKey?: string) =>
    requestJson<DecisionReport>(`/v1/decisions/${encodeURIComponent(id)}`, { apiKey }),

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
