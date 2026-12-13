import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type {
  ApiRecourseResult,
  ApiRecourseStatus,
  DecisionResponse,
  FieldValue,
  SchemaResponse,
} from '../api/types';
import type { LiveReport } from '../state/liveReport';

/** Real responses recorded from the deployed bundle (docs/recorded-demo.json), when present. */
const RECORDED_PATH = resolve(__dirname, '../../../../docs/recorded-demo.json');

interface RecordedCase {
  id: string;
  recourse_status: ApiRecourseStatus;
  request: Record<string, FieldValue>;
  decisions_response: { status_code: number; body: DecisionResponse };
  recourse_response: { status_code: number; body: ApiRecourseResult };
}

export const hasRecordedDemo = existsSync(RECORDED_PATH);

function load(): RecordedCase[] {
  if (!hasRecordedDemo) {
    return [];
  }
  const parsed = JSON.parse(readFileSync(RECORDED_PATH, 'utf8')) as { cases: RecordedCase[] };
  return parsed.cases;
}

export function recordedCase(status: ApiRecourseStatus): RecordedCase {
  const found = load().find((item) => item.recourse_status === status);
  if (!found) {
    throw new Error(`no recorded case with status ${status}`);
  }
  return found;
}

export function liveReportFrom(item: RecordedCase): LiveReport {
  return {
    inputs: item.request,
    response: item.decisions_response.body,
    recourse: item.recourse_response.body,
    recourseFailed: false,
  };
}

/** A schema with the labels the report needs; the real one comes from GET /v1/schema. */
export const MINI_SCHEMA: SchemaResponse = {
  dataset_id: 'test',
  version: '1',
  features: [
    {
      name: 'LIMIT_BAL',
      label_key: 'feature.LIMIT_BAL.label',
      type: 'numeric',
      role: 'feature',
      mutability: 'immutable',
      bounds: { min: 10000, max: 1000000 },
    },
    {
      name: 'PAY_0',
      label_key: 'feature.PAY_0.label',
      type: 'numeric',
      role: 'feature',
      mutability: 'time_gated',
      bounds: { min: -2, max: 9 },
      step: 1,
    },
    {
      name: 'PAY_AMT1',
      label_key: 'feature.PAY_AMT1.label',
      type: 'numeric',
      role: 'feature',
      mutability: 'mutable',
      bounds: { min: 0, max: 1000000 },
      step: 1000,
    },
  ],
};

/** A JSON Response for a mocked fetch. */
export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}
