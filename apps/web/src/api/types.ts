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
