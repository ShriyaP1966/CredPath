import type { CredPathStatus } from '../domain/status';
import type { DecisionReport, FieldValue, RecoursePath, SampleApplicant, WarrantyLevel } from './types';

export interface RecordedDemoMetadata {
  model_version: string;
  bundle_hash: string;
  config_hash: string;
  recorded_at: string;
}

export interface RecordedDemoCase {
  sample: SampleApplicant;
  decision: DecisionReport;
}

export interface RecordedDemoBundle {
  metadata: RecordedDemoMetadata;
  cases: RecordedDemoCase[];
}

const recordedDemoModules = import.meta.glob<{ default?: unknown }>('../data/recorded-demo.json');

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

function isFieldValueRecord(value: unknown): value is Record<string, FieldValue> {
  if (!isRecord(value)) {
    return false;
  }
  return Object.values(value).every(
    (item) => typeof item === 'number' || typeof item === 'string' || typeof item === 'boolean',
  );
}

function mapStatus(recourseStatus: string): CredPathStatus {
  if (recourseStatus === 'feasible' || recourseStatus === 'low_warranty') {
    return 'rejected_with_path';
  }
  return 'rejected_no_path';
}

function mapSummaryKey(recourseStatus: string): string {
  if (recourseStatus === 'feasible' || recourseStatus === 'low_warranty') {
    return 'report.summary.rejectedWithPath';
  }
  return 'report.summary.rejectedNoPath';
}

function mapSampleKeys(recourseStatus: string): { labelKey: string; summaryKey: string } {
  if (recourseStatus === 'feasible') {
    return {
      labelKey: 'demo.samples.recordedFeasible.label',
      summaryKey: 'demo.samples.recordedFeasible.summary',
    };
  }
  if (recourseStatus === 'low_warranty') {
    return {
      labelKey: 'demo.samples.recordedLowWarranty.label',
      summaryKey: 'demo.samples.recordedLowWarranty.summary',
    };
  }
  return {
    labelKey: 'demo.samples.recordedNoPath.label',
    summaryKey: 'demo.samples.recordedNoPath.summary',
  };
}

function mapWarrantyLevel(score: number): WarrantyLevel {
  if (score >= 0.8) return 'high';
  if (score >= 0.5) return 'medium';
  if (score > 0) return 'low';
  return 'none';
}

function mapRecoursePath(raw: unknown, caseId: string, index: number): RecoursePath | null {
  if (!isRecord(raw) || !Array.isArray(raw.steps) || !isRecord(raw.warranty)) {
    return null;
  }
  const warranty = raw.warranty;
  const warrantyScore = typeof warranty.warranty === 'number' ? warranty.warranty : 0;
  const ciLow = typeof warranty.ci_low === 'number' ? warranty.ci_low : warrantyScore;
  const ciHigh = typeof warranty.ci_high === 'number' ? warranty.ci_high : warrantyScore;

  const steps = raw.steps
    .filter(isRecord)
    .map((step) => {
      const feature = isNonEmptyString(step.feature) ? step.feature : 'unknown';
      const fromVal = typeof step.from_value === 'number' || typeof step.from_value === 'string'
        ? step.from_value
        : 0;
      const toVal = typeof step.to_value === 'number' || typeof step.to_value === 'string'
        ? step.to_value
        : 0;
      const months = typeof step.lead_time_months === 'number' ? step.lead_time_months : 0;
      return {
        feature,
        label_key: `feature.${feature}.label`,
        action_key: 'report.whatIf.stepAction',
        action_params: { months },
        from_value: fromVal,
        to_value: toVal,
      };
    });

  return {
    id: `${caseId}-path-${index + 1}`,
    title_key: 'report.paths.optionTitle',
    estimated_months: typeof raw.lead_time_months === 'number' ? raw.lead_time_months : 0,
    warranty_score: warrantyScore,
    warranty_ci: [ciLow, ciHigh],
    warranty_level: mapWarrantyLevel(warrantyScore),
    noise_assumption_key: 'warranty.noise.gaussian',
    steps,
  };
}

function parseRecordedCase(
  raw: unknown,
  metadata: RecordedDemoMetadata,
): RecordedDemoCase | null {
  if (!isRecord(raw) || !isNonEmptyString(raw.id) || !isFieldValueRecord(raw.request)) {
    return null;
  }
  const decResp = isRecord(raw.decisions_response) ? raw.decisions_response : null;
  const decBody = decResp && isRecord(decResp.body) ? decResp.body : null;
  const dec = decBody && isRecord(decBody.decision) ? decBody.decision : null;
  const recResp = isRecord(raw.recourse_response) ? raw.recourse_response : null;
  const recBody = recResp && isRecord(recResp.body) ? recResp.body : null;

  if (!dec || !recBody) {
    return null;
  }

  const risk = typeof dec.risk === 'number' ? dec.risk : 0.5;
  const approvalThreshold = typeof dec.approval_threshold === 'number' ? dec.approval_threshold : 0.5;
  const recourseStatus = isNonEmptyString(recBody.status) ? recBody.status : 'no_feasible_path';
  const rawPaths = Array.isArray(recBody.paths) ? recBody.paths : [];
  const recoursePaths = rawPaths
    .map((p, idx) => mapRecoursePath(p, raw.id as string, idx))
    .filter((p): p is RecoursePath => p !== null);

  const reasonKeys = Array.isArray(recBody.reason_keys)
    ? recBody.reason_keys
        .filter(isRecord)
        .filter((item) => isNonEmptyString(item.key))
        .map((item) => ({
          key: item.key as string,
          params: isRecord(item.params)
            ? (item.params as Record<string, string | number>)
            : undefined,
        }))
    : undefined;

  const { labelKey, summaryKey } = mapSampleKeys(recourseStatus);

  const decision: DecisionReport = {
    id: raw.id,
    created_at: metadata.recorded_at,
    status: mapStatus(recourseStatus),
    score: Math.max(0, Math.min(1, 1 - risk)),
    threshold: Math.max(0, Math.min(1, 1 - approvalThreshold)),
    summary_key: mapSummaryKey(recourseStatus),
    review_requested: false,
    inputs: raw.request,
    reasons: [],
    recourse_status: recourseStatus as DecisionReport['recourse_status'],
    recourse_reason_keys: reasonKeys,
    recourse_paths: recoursePaths,
    lender_detail: {
      bundle_hash: metadata.bundle_hash,
      model_version: metadata.model_version,
      policy_version: metadata.config_hash,
      shap_lime_agreement: 1,
      reliability_score: 1,
      attributions: [],
    },
  };

  return {
    sample: {
      id: raw.id,
      label_key: labelKey,
      summary_key: summaryKey,
      decision_id: raw.id,
      values: raw.request,
    },
    decision,
  };
}

/**
 * Strictly parse a recorded-demo JSON payload.
 * Returns null if required metadata or valid cases are missing.
 */
export function parseRecordedDemoPayload(raw: unknown): RecordedDemoBundle | null {
  if (!isRecord(raw)) {
    return null;
  }
  if (
    !isNonEmptyString(raw.model_version) ||
    !isNonEmptyString(raw.bundle_hash) ||
    !isNonEmptyString(raw.config_hash) ||
    !isNonEmptyString(raw.recorded_at)
  ) {
    return null;
  }

  const rawCases = Array.isArray(raw.cases) ? raw.cases : null;
  if (!rawCases || rawCases.length === 0) {
    return null;
  }

  const metadata: RecordedDemoMetadata = {
    model_version: raw.model_version,
    bundle_hash: raw.bundle_hash,
    config_hash: raw.config_hash,
    recorded_at: raw.recorded_at,
  };

  const cases: RecordedDemoCase[] = [];
  for (const item of rawCases) {
    const parsed = parseRecordedCase(item, metadata);
    if (parsed) {
      cases.push(parsed);
    }
  }
  if (cases.length === 0) {
    return null;
  }

  return { metadata, cases };
}

/**
 * Lazily load recorded-demo.json if present in src/data/.
 * Returns null when absent, empty, or invalid.
 */
export async function loadRecordedDemo(): Promise<RecordedDemoBundle | null> {
  const loader = Object.values(recordedDemoModules)[0];
  if (!loader) {
    return null;
  }
  try {
    const loaded = await loader();
    const payload = isRecord(loaded) && 'default' in loaded ? loaded.default : loaded;
    return parseRecordedDemoPayload(payload);
  } catch {
    return null;
  }
}
