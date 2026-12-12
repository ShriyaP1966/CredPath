/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Optional API origin. Empty or missing means same-origin. */
  readonly VITE_API_BASE_URL?: string;
  /** Provenance surfaced in the footer; populated from the deployed bundle. */
  readonly VITE_BUNDLE_ID?: string;
  readonly VITE_MODEL_VERSION?: string;
  readonly VITE_CALIBRATED_AT?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
