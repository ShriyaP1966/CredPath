import { useQueries, useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../api/client';
import { StatusBadge } from '../components/status/StatusBadge';
import { LoadingSkeleton } from '../components/ui/LoadingSkeleton';

export default function DemoPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const samplesQuery = useQuery({
    queryKey: ['samples'],
    queryFn: credPathApi.getSamples,
  });

  const samples = samplesQuery.data ?? [];
  const decisionQueries = useQueries({
    queries: samples.map((sample) => ({
      queryKey: ['decision', sample.decision_id],
      queryFn: () => credPathApi.getDecision(sample.decision_id!),
      enabled: Boolean(sample.decision_id),
    })),
  });

  const openSample = async (index: number) => {
    const sample = samples[index];
    if (!sample) {
      return;
    }
    if (sample.decision_id) {
      navigate(`/report/${encodeURIComponent(sample.decision_id)}`);
      return;
    }
    const created = await credPathApi.createDecision(sample.values);
    navigate(`/report/${encodeURIComponent(created.id)}`);
  };

  return (
    <article className="mx-auto max-w-[var(--cp-container-max)] space-y-8 py-8 sm:py-12">
      <header className="space-y-3">
        <p className="text-sm font-semibold uppercase tracking-[0.06em] text-brand">
          {t('demo.eyebrow')}
        </p>
        <h1 className="text-3xl font-bold tracking-[-0.025em] text-ink sm:text-4xl">
          {t('demo.title')}
        </h1>
        <p className="max-w-2xl text-base text-ink-muted">{t('demo.intro')}</p>
      </header>

      <section
        aria-labelledby="demo-samples-heading"
        className="rounded-card border border-line bg-surface p-5 shadow-card sm:p-6"
      >
        <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
          <h2 id="demo-samples-heading" className="text-lg font-semibold text-ink">
            {t('demo.samples.title')}
          </h2>
          <p className="text-sm text-ink-muted">{t('demo.samples.subtitle')}</p>
        </div>

        {samplesQuery.isLoading ? (
          <LoadingSkeleton lines={2} cards={2} className="mt-4" />
        ) : samplesQuery.isError ? (
          <div role="alert" className="mt-4 space-y-3">
            <p className="text-sm text-ink-muted">{t('demo.samples.error')}</p>
            <button
              type="button"
              onClick={() => {
                void samplesQuery.refetch();
              }}
              className="inline-flex min-h-11 items-center rounded-control border border-line-strong bg-surface px-4 text-sm font-semibold text-ink hover:bg-canvas"
            >
              {t('common.retry')}
            </button>
          </div>
        ) : samples.length === 0 ? (
          <p className="mt-4 text-sm text-ink-muted">{t('demo.samples.empty')}</p>
        ) : (
          <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {samples.map((sample, index) => {
              const decision = decisionQueries[index]?.data;
              return (
                <li key={sample.id}>
                  <button
                    type="button"
                    onClick={() => {
                      void openSample(index);
                    }}
                    className="flex min-h-11 w-full flex-col items-start gap-2 rounded-control border border-line bg-canvas p-4 text-left transition-colors hover:border-brand hover:bg-mint-soft"
                  >
                    <span className="font-display text-base font-semibold text-ink">
                      {t(sample.label_key)}
                    </span>
                    {decision ? <StatusBadge status={decision.status} /> : null}
                    <span className="text-sm text-ink-muted">{t(sample.summary_key)}</span>
                    <span className="text-sm font-semibold text-brand">
                      {t('demo.samples.open')}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-card border border-line bg-surface p-5">
          <h2 className="text-lg font-semibold text-ink">{t('demo.how.title')}</h2>
          <ol className="mt-3 space-y-3 text-sm text-ink-muted">
            <li className="flex gap-3">
              <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-pill bg-chrome font-mono text-xs font-medium text-paper">
                1
              </span>
              <span>{t('demo.how.one')}</span>
            </li>
            <li className="flex gap-3">
              <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-pill bg-chrome font-mono text-xs font-medium text-paper">
                2
              </span>
              <span>{t('demo.how.two')}</span>
            </li>
            <li className="flex gap-3">
              <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-pill bg-chrome font-mono text-xs font-medium text-paper">
                3
              </span>
              <span>{t('demo.how.three')}</span>
            </li>
          </ol>
        </section>
        <section className="rounded-card border border-brand/30 bg-mint-soft p-5">
          <h2 className="text-lg font-semibold text-ink">{t('demo.own.title')}</h2>
          <p className="mt-2 text-sm text-ink-muted">{t('demo.own.body')}</p>
          <Link
            to="/check"
            className="mt-4 inline-flex min-h-11 items-center rounded-control bg-brand px-4 text-sm font-semibold text-on-brand transition-colors hover:bg-brand-strong"
          >
            {t('demo.own.cta')}
          </Link>
        </section>
      </div>
    </article>
  );
}
