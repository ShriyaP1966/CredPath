import { useTranslation } from 'react-i18next';

export interface PlaceholderPageProps {
  titleKey: string;
}

export function PlaceholderPage({ titleKey }: PlaceholderPageProps) {
  const { t } = useTranslation();

  return (
    <article className="mx-auto max-w-3xl py-10 sm:py-14">
      <p className="text-sm font-semibold uppercase tracking-wide text-brand">
        {t('placeholder.eyebrow')}
      </p>
      <h1 className="mt-3 text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
        {t(titleKey)}
      </h1>
      <p className="mt-4 max-w-2xl text-lg text-ink-muted">{t('placeholder.body')}</p>
    </article>
  );
}
