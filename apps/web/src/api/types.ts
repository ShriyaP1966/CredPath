import type { CredPathStatus } from '../domain/status';

export type FeatureType = 'numeric' | 'categorical' | 'ordinal' | 'binary';

export interface SchemaFeature {
  name: string;
  label_key: string;
  help_key?: string;
  unit_key?: string;
  type: FeatureType;
  role: 'feature' | 'protected' | 'id' | 'excluded';
  mutability: 'immutable' | 'mutable' | 'time_gated';
  bounds?: { min: number; max: number };
  step?: number;
  categories?: Array<string | number>;
  derived?: { formula: string; inputs: string[] };
}

export interface SchemaResponse {
  dataset_id: string;
  version: string;
  features: SchemaFeature[];
}

export type FieldValue = number | string | boolean;

export interface SampleApplicant {
  id: string;
  label_key: string;
  summary_key: string;
  decision_id?: string;
  values: Record<string, FieldValue>;
}

export interface ReasonFactor {
  feature: string;
  label_key: string;
  direction: 'helps' | 'hurts' | 'neutral';
  impact: number;
  display_value: string;
  plain_text_key: string;
  plain_text_params?: Record<string, string | number>;
}

export type WarrantyLevel = 'high' | 'medium' | 'low' | 'none';

export interface RecourseStep {
  feature: string;
  label_key: string;
  from_value: string | number;
  to_value: string | number;
  action_key: string;
  action_params?: Record<string, string | number>;
}

export interface RecoursePath {
  id: string;
  title_key: string;
  steps: RecourseStep[];
  estimated_months: number;
  effort_level: 'low' | 'medium' | 'high';
  warranty_level: WarrantyLevel;
  warranty_score: number;
  warranty_ci?: [number, number];
  verification_status: 'verified' | 'verifying' | 'unavailable';
}

export interface AttributionEntry {
  feature: string;
  label_key: string;
  shap_value: number;
  lime_value: number;
}

export interface DecisionReport {
  id: string;
  created_at: string;
  status: CredPathStatus;
  score: number;
  threshold: number;
  summary_key: string;
  summary_params?: Record<string, string | number>;
  reliability_note_key?: string;
  review_requested: boolean;
  review_status?: 'pending' | 'completed';
  inputs: Record<string, FieldValue>;
  reasons: ReasonFactor[];
  recourse_status?: 'feasible' | 'low_warranty' | 'no_feasible_path';
  recourse_reason_keys?: Array<{ key: string; params?: Record<string, string | number> }>;
  recourse_paths: RecoursePath[];
  lender_detail?: {
    bundle_hash: string;
    model_version: string;
    policy_version: string;
    shap_lime_agreement: number;
    reliability_score: number;
    attributions: AttributionEntry[];
  };
}

export interface DecisionListItem {
  id: string;
  created_at: string;
  status: CredPathStatus;
  score: number;
  review_requested: boolean;
  warranty_level: WarrantyLevel;
}

export interface FairnessGroupMetric {
  group_key: string;
  approval_rate: number;
  recourse_rate: number;
  sample_size: number;
}

export interface FairnessResponse {
  attribute_key: string;
  parity_gap: number;
  groups: FairnessGroupMetric[];
}

export interface AuditVerifyResponse {
  valid: boolean;
  checked_entries: number;
  last_hash: string;
  verified_at: string;
}

/*
 * What the deployed API really returns for POST /v1/decisions and POST /v1/recourse
 * (contracts/openapi.json, docs/recorded-demo.json). Nothing here is added by the web app.
 * The DecisionReport family above is a different, older shape that only a server with stored
 * decisions could produce; the report page no longer uses it.
 */
export type ApiScalar = boolean | number | string;

export interface ApiKeyedMessage {
  key: string;
  params?: Record<string, ApiScalar>;
}

export interface ApiProvenance {
  model_version: string;
  bundle_hash: string;
  config_hash: string;
  created_at: string;
}

export interface ApiDecision {
  decision: 'approved' | 'rejected';
  /** Calibrated probability of the adverse outcome, 0 to 1; lower is safer. */
  risk: number;
  approval_threshold: number;
  input_hash: string;
  provenance: ApiProvenance;
  review_reason_keys?: ApiKeyedMessage[];
}

export interface ApiAttribution {
  feature: string;
  value: number;
}

export interface ApiExplanation {
  attributions: ApiAttribution[];
  lime_weights?: ApiAttribution[];
  base_value?: number | null;
  agreement?: number | null;
  reliability?: { score: number; stable: boolean } | null;
  reason_keys?: ApiKeyedMessage[];
}

export interface ApiWarranty {
  value: number;
  ci_low: number;
  ci_high: number;
  model_shift_validity: number;
  noise_validity: number;
  n_models: number;
  n_noise: number;
}

export interface ApiRecourseStep {
  feature: string;
  from: ApiScalar;
  to: ApiScalar;
  lead_time_months: number;
  cost: number;
  message?: ApiKeyedMessage | null;
}

export interface ApiRoadmapMilestone {
  months: number;
  step_indices: number[];
  message?: ApiKeyedMessage | null;
}

export interface ApiRecoursePath {
  steps: ApiRecourseStep[];
  cost: number;
  lead_time_months: number;
  predicted_risk: number;
  warranty?: ApiWarranty | null;
  roadmap?: ApiRoadmapMilestone[];
}

export type ApiRecourseStatus = 'feasible' | 'low_warranty' | 'no_feasible_path';

export interface ApiRecourseResult {
  status: ApiRecourseStatus;
  paths?: ApiRecoursePath[];
  reason_keys?: ApiKeyedMessage[];
  margin_used?: number | null;
  provenance: ApiProvenance;
}

export interface DecisionResponse {
  decision: ApiDecision;
  explanation?: ApiExplanation | null;
  recourse?: ApiRecourseResult | null;
}

export interface EvidenceSeriesPoint {
  label_key: string;
  value: number;
  ci_low?: number;
  ci_high?: number;
}

export interface EvidenceChart {
  id: string;
  title_key: string;
  summary_key: string;
  methodology_key: string;
  unit_key: string;
  sample_size: number;
  points: EvidenceSeriesPoint[];
}

export interface EvidenceResponse {
  generated_at: string;
  charts: EvidenceChart[];
}

export interface VersionResponse {
  version?: string;
  model_version?: string;
  bundle_hash?: string;
  calibrated?: boolean | string;
}
