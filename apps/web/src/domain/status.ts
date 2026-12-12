/**
 * The five ordered CredPath states from the product plan. IDs are stable
 * contract values: locale keys are `status.<id>.label` and
 * `status.<id>.description`, and the API will map its status enum to these.
 */
export const CREDPATH_STATUSES = [
  'approved',
  'approved_verified',
  'review',
  'rejected_with_path',
  'rejected_no_path',
] as const;

export type CredPathStatus = (typeof CREDPATH_STATUSES)[number];
