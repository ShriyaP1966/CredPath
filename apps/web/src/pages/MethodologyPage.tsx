import { useTranslation } from 'react-i18next';

const SECTIONS = ['meaning', 'notMeaning', 'noiseModel', 'limits'] as const;

export default function MethodologyPage() {
  const { t } = useTranslation();

  return (
    <article className="mx-auto max-w-3xl space-y-6 py-8 sm:py-12">
      <header className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-[0.06em] text-brand">
          {t('docsPages.methodology.eyebrow')}
        </p>
        <h1 className="text-3xl font-bold tracking-[-0.025em] text-ink">
          {t('docsPages.methodology.title')}
        </h1>
        <p className="text-base text-ink-muted">{t('docsPages.methodology.intro')}</p>
      </header>

      <div className="space-y-4">
        {SECTIONS.map((key) => (
          <section key={key} className="rounded-card border border-line bg-surface p-5 shadow-card">
            <h2 className="text-lg font-semibold text-ink">
              {t(`docsPages.methodology.sections.${key}.title`)}
            </h2>
            <p className="mt-2 text-sm text-ink-muted">
              {t(`docsPages.methodology.sections.${key}.body`)}
            </p>
          </section>
        ))}
      </div>
    </article>
  );
}
