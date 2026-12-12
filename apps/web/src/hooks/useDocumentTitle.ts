import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';

/** Keeps the browser tab title translated without duplicating it in index.html. */
export function useDocumentTitle(): void {
  const { t, i18n } = useTranslation();

  useEffect(() => {
    document.title = t('app.documentTitle');
  }, [t, i18n.resolvedLanguage]);
}
