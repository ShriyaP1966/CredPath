// Stand-in for the schema types. In the real app, generate API types from contracts/openapi.json
// (rules: "API types generated from OpenAPI, never hand-written"). Shape mirrors
// contracts/feature_schema.json.

export type FeatureType = 'numeric' | 'categorical' | 'ordinal' | 'binary';

export interface SchemaFeature {
  name: string;
  label_key: string;
  type: FeatureType;
  role: 'feature' | 'protected' | 'id' | 'excluded';
  mutability: 'immutable' | 'mutable' | 'time_gated';
  bounds?: { min: number; max: number };
  step?: number;
  categories?: Array<string | number>;
  derived?: { formula: string; inputs: string[] };
}

export type FieldValue = number | string | boolean;

export interface MessageKey {
  key: string;
  params?: Record<string, string | number>;
}
