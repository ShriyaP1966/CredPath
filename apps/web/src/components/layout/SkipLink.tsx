import { useTranslation } from 'react-i18next';

/** First focusable element on every page; reveals itself on keyboard focus. */
export function SkipLink() {
  const { t } = useTranslation();

  return (
    <a
      href="#main-content"
      className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:inline-flex focus:min-h-11 focus:items-center focus:rounded-pill focus:bg-chrome focus:px-5 focus:text-base focus:font-medium focus:text-paper focus:shadow-card focus:ring-2 focus:ring-mint"
    >
      {t('shell.skipToContent')}
    </a>
  );
}
