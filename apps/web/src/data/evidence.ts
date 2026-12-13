/**
 * Shape of `evidence.json`: real evaluation numbers copied from `reports/report.md`.
 *
 * The page used to fetch this from an API endpoint that does not exist; it now loads the file
 * that ships with the app. Nothing here is computed: every number is copied from the report and
 * `report_lines` says where. Text lives in the locale files, so every `*_key` is a locale key.
 */

export interface EvidencePoint {
  label_key: string;
  value: number;
  ci_low?: number;
  ci_high?: number;
}

export interface EvidenceChartData {
  id: string;
  /** Lines of reports/report.md the numbers were copied from (for reviewers; never shown). */
  report_lines: string;
  title_key: string;
  summary_key: string;
  methodology_key: string;
  unit_key: string;
  /** Absent when the report gives no sample size for the measure. */
  sample_size?: number;
  /** Extra numbers or strings copied from the report, passed to the summary text. */
  params?: Partial<Record<string, string | number>>;
  points: EvidencePoint[];
}

export interface EvidenceSource {
  report: string;
  dataset_id: string;
  bundle_version: string;
  bundle_hash: string;
  config_hash: string;
  seed: number;
  test_rows: number;
}

export interface EvidenceData {
  source: EvidenceSource;
  charts: EvidenceChartData[];
}
