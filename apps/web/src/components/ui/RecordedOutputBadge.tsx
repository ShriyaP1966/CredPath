import { useTranslation } from 'react-i18next';
import type { RecordedDemoMetadata } from '../../api/recordedDemo';

const HASH_PREFIX_LENGTH = 12;

export function RecordedOutputBadge({ metadata }: { metadata: RecordedDemoMetadata }) {
  const { t, i18n } = useTranslation();
  const shortBundleHash = metadata.bundle_hash.slice(0, HASH_PREFIX_LENGTH);
  const shortConfigHash = metadata.config_hash.slice(0, HASH_PREFIX_LENGTH);
  const parsedDate = new Date(metadata.recorded_at);
  const formattedDate = Number.isNaN(parsedDate.getTime())
    ? metadata.recorded_at
    : new Intl.DateTimeFormat(i18n.language || 'en', {
        dateStyle: 'medium',
        timeStyle: 'short',
      }).format(parsedDate);

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="inline-flex items-center gap-1.5 rounded-pill border border-status-review-border bg-status-review-bg px-2.5 py-0.5 text-xs font-semibold text-status-review-fg">
        <svg
          aria-hidden="true"
          viewBox="0 0 16 16"
          fill="currentColor"
          className="size-3.5 shrink-0"
        >
          <path d="M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1Zm.75 3.75a.75.75 0 0 0-1.5 0v3.5c0 .2.08.39.22.53l2.25 2.25a.75.75 0 1 0 1.06-1.06L8.75 7.94V4.75Z" />
        </svg>
        <span>{t('demo.samples.recordedBadge')}</span>
      </span>
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-muted">
        <span>{t('demo.samples.provenanceModel', { model: metadata.model_version })}</span>
        <span title={metadata.bundle_hash} className="font-mono">
          {t('demo.samples.provenanceBundle', { hash: shortBundleHash })}
        </span>
        <span title={metadata.config_hash} className="font-mono">
          {t('demo.samples.provenanceConfig', { hash: shortConfigHash })}
        </span>
        <span>{t('demo.samples.provenanceDate', { date: formattedDate })}</span>
      </span>
    </div>
  );
}
