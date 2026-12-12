import { useTranslation } from 'react-i18next';
import type { CredPathStatus } from '../../domain/status';
import { STATUS_ICONS } from './StatusIcon';

/**
 * Status is never conveyed by color alone: every badge renders a distinct icon
 * shape plus its translated label.
 */
const STATUS_CLASSES: Record<CredPathStatus, string> = {
  approved: 'border-status-approved-border bg-status-approved-bg text-status-approved-fg',
  approved_verified:
    'border-status-approved-verified-border bg-status-approved-verified-bg text-status-approved-verified-fg',
  review: 'border-status-review-border bg-status-review-bg text-status-review-fg',
  rejected_with_path:
    'border-status-rejected-with-path-border bg-status-rejected-with-path-bg text-status-rejected-with-path-fg',
  rejected_no_path:
    'border-status-rejected-no-path-border bg-status-rejected-no-path-bg text-status-rejected-no-path-fg',
};

export interface StatusBadgeProps {
  status: CredPathStatus;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const { t } = useTranslation();
  const Icon = STATUS_ICONS[status];

  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-badge border px-2.5 py-1 text-sm font-medium leading-tight transition-[background-color,border-color,color] duration-200 ease-out ${STATUS_CLASSES[status]}`}
    >
      <Icon />
      <span>{t(`status.${status}.label`)}</span>
    </span>
  );
}
