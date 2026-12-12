import { useTranslation } from 'react-i18next';
import { isDraftLocale } from '../../i18n';

/**
 * Visible notice whenever the active locale is still marked `_meta.status === "draft"`.
 * Prevents machine-assisted translations from being mistaken for reviewed copy.
 */
export function DraftTranslationBanner() {
  const { t, i18n } = useTranslation();
  const activeLanguage = i18n.resolvedLanguage ?? i18n.language;

  if (!isDraftLocale(activeLanguage)) {
    return null;
  }

  return (
    <div
      role="note"
      aria-label={t('shell.draftNotice.title')}
      className="mx-auto mt-4 max-w-[var(--cp-layout-max)] rounded-md border border-status-review-border bg-status-review-bg px-4 py-3 text-sm text-status-review-fg cp-no-print"
    >
      <p className="font-semibold">{t('shell.draftNotice.title')}</p>
      <p className="mt-1">{t('shell.draftNotice.body')}</p>
    </div>
  );
}
