import { useTranslation } from 'react-i18next';

/** Persistent, directly below the header: nothing is saved in demo mode. */
export function DisclaimerStrip() {
  const { t } = useTranslation();

  return (
    <div className="border-b border-line bg-disclaimer text-ink cp-no-print">
      <div className="mx-auto max-w-[var(--cp-container-max)] px-[var(--cp-space-gutter)] py-2 text-[13px]">
        <p>{t('shell.disclaimerStrip')}</p>
      </div>
    </div>
  );
}
