import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../api/client';
import { CREDPATH_STATUSES } from '../domain/status';
import { StatusBadge } from '../components/status/StatusBadge';

const PROCESS_STEPS = ['one', 'two', 'three'] as const;
const TRUST_ITEMS = ['warranty', 'reliability', 'auditChain', 'fairness'] as const;
const LINK_CARDS = [
  { to: '/check', titleKey: 'shell.nav.check', bodyKey: 'home.links.checkBody' },
  { to: '/console', titleKey: 'shell.nav.console', bodyKey: 'home.links.consoleBody' },
  { to: '/evidence', titleKey: 'shell.nav.evidence', bodyKey: 'home.links.evidenceBody' },
] as const;

const TRUST_PATHS: Record<(typeof TRUST_ITEMS)[number], string> = {
  warranty:
    'M12 3.2 19 6v5.2c0 4.2-2.8 7.7-7 9.1-4.2-1.4-7-4.9-7-9.1V6l7-2.8Z M8.7 11.8l2.4 2.4 4.6-4.8',
  reliability: 'M4 17V9M10 17V5M16 17v-4M22 17V7',
  auditChain: 'M8 7h8M8 12h8M8 17h8M4 4v16',
  fairness: 'M12 4v16M5 8h14M7.5 8l-3 6h6l-3-6ZM16.5 8l-3 6h6l-3-6Z',
};

function TrustIcon({ path }: { path: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="size-6 text-brand" fill="none">
      <path
        d={path}
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function HomePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const samplesQuery = useQuery({
    queryKey: ['samples'],
    queryFn: credPathApi.getSamples,
  });

  const firstSample = samplesQuery.data?.[0];
  const sampleDecisionId = firstSample?.decision_id;

  const previewQuery = useQuery({
    queryKey: ['decision', sampleDecisionId],
    queryFn: () => credPathApi.getDecision(sampleDecisionId!),
    enabled: Boolean(sampleDecisionId),
  });

  const preview = previewQuery.data;
  const previewPath = preview?.recourse_paths[0];
  const warrantyPercent = previewPath ? Math.round(previewPath.warranty_score * 100) : undefined;

  const handleTrySample = async () => {
    if (sampleDecisionId) {
      navigate(`/report/${encodeURIComponent(sampleDecisionId)}`);
      return;
    }
    if (firstSample) {
      const created = await credPathApi.createDecision(firstSample.values);
      navigate(`/report/${encodeURIComponent(created.id)}`);
      return;
    }
    navigate('/demo');
  };

  return (
    <div className="mx-auto max-w-[var(--cp-container-max)] space-y-14 py-8 sm:py-12">
      {/* Hero + live preview card */}
      <section aria-labelledby="hero-heading" className="grid gap-8 lg:grid-cols-12 lg:items-start">
        <div className="space-y-5 lg:col-span-7">
          <p className="text-xs font-semibold uppercase tracking-[0.06em] text-brand">
            {t('home.eyebrow')}
          </p>
          <h1
            id="hero-heading"
            className="text-[1.75rem] font-bold leading-[1.15] tracking-[-0.025em] text-ink sm:text-[2.5rem]"
          >
            {t('home.title')}
          </h1>
          <p className="max-w-2xl text-base text-ink-muted sm:text-lg">{t('home.intro')}</p>

          <div className="flex flex-col gap-3 pt-1 sm:flex-row sm:flex-wrap">
            <button
              type="button"
              onClick={() => {
                void handleTrySample();
              }}
              className="inline-flex min-h-11 items-center justify-center rounded-control bg-brand px-5 text-sm font-semibold text-on-brand transition-colors hover:bg-brand-strong"
            >
              {t('home.cta.tryDemo')}
            </button>
            <Link
              to="/evidence"
              className="inline-flex min-h-11 items-center justify-center rounded-control border border-line-strong bg-surface px-5 text-sm font-semibold text-ink transition-colors hover:bg-mint-soft"
            >
              {t('home.cta.seeEvidence')}
            </Link>
            <Link
              to="/console"
              className="inline-flex min-h-11 items-center justify-center rounded-control px-3 text-sm font-medium text-ink-muted underline-offset-4 transition-colors hover:text-brand hover:underline"
            >
              {t('home.cta.openConsole')}
            </Link>
          </div>
        </div>

        <aside
          aria-labelledby="preview-heading"
          className="rounded-card border border-line bg-surface p-5 shadow-card lg:col-span-5"
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.06em] text-ink-subtle">
                {t('home.preview.eyebrow')}
              </p>
              <h2 id="preview-heading" className="mt-1 text-lg font-semibold text-ink">
                {t('home.preview.title')}
              </h2>
            </div>
            <span className="rounded-pill bg-surface-subtle px-2.5 py-1 text-[11px] font-semibold text-ink-muted">
              {t('shell.demoMode')}
            </span>
          </div>

          {samplesQuery.isLoading || previewQuery.isLoading ? (
            <p className="mt-4 text-sm text-ink-muted">{t('common.loading')}</p>
          ) : samplesQuery.isError || previewQuery.isError ? (
            <div className="mt-4 space-y-2">
              <p className="text-sm text-ink-muted">{t('home.preview.unavailable')}</p>
              <button
                type="button"
                onClick={() => {
                  void samplesQuery.refetch();
                  if (sampleDecisionId) {
                    void previewQuery.refetch();
                  }
                }}
                className="inline-flex min-h-11 items-center rounded-control border border-line-strong px-3 text-sm font-medium text-ink hover:bg-canvas"
              >
                {t('common.retry')}
              </button>
            </div>
          ) : preview ? (
            <div className="mt-4 space-y-4">
              <StatusBadge status={preview.status} />
              <p className="text-sm text-ink-muted">
                {t(preview.summary_key, preview.summary_params ?? {})}
              </p>

              {previewPath ? (
                <div className="rounded-control border border-line bg-canvas p-3">
                  <p className="text-xs font-semibold uppercase tracking-[0.06em] text-ink-subtle">
                    {t('home.preview.pathTitle')}
                  </p>
                  <ol className="mt-2 space-y-1.5 text-sm text-ink">
                    {previewPath.steps.slice(0, 3).map((step) => (
                      <li key={step.feature} className="flex gap-2">
                        <span aria-hidden="true" className="mt-0.5 text-brand">
                          {t('home.preview.stepArrow')}
                        </span>
                        <span>{t(step.label_key)}</span>
                      </li>
                    ))}
                  </ol>
                  <p className="mt-2 text-xs text-ink-muted">
                    {t('home.preview.pathCount', { count: preview.recourse_paths.length })}
                  </p>
                </div>
              ) : null}

              {warrantyPercent !== undefined ? (
                <p className="inline-flex flex-wrap items-center gap-2 rounded-pill bg-mint px-3 py-1.5 text-sm font-semibold text-on-mint">
                  {t('home.preview.warranty', { percent: warrantyPercent })}
                </p>
              ) : null}

              <p className="text-xs text-ink-subtle">{t('home.preview.sampleDisclaimer')}</p>

              <Link
                to={`/report/${encodeURIComponent(preview.id)}`}
                className="inline-flex min-h-11 items-center text-sm font-semibold text-brand underline underline-offset-4"
              >
                {t('home.preview.viewReport')}
              </Link>
            </div>
          ) : (
            <p className="mt-4 text-sm text-ink-muted">{t('home.preview.empty')}</p>
          )}
        </aside>
      </section>

      {/* Ordered status ladder */}
      <section aria-labelledby="ladder-heading" className="space-y-4">
        <div>
          <h2 id="ladder-heading" className="text-2xl font-semibold text-ink">
            {t('home.ladder.title')}
          </h2>
          <p className="mt-1 text-sm text-ink-muted">{t('home.ladder.subtitle')}</p>
        </div>
        <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {CREDPATH_STATUSES.map((status) => (
            <li
              key={status}
              className="flex flex-col gap-3 rounded-card border border-line bg-surface p-4 shadow-card"
            >
              <StatusBadge status={status} />
              <p className="text-sm text-ink-muted">{t(`status.${status}.description`)}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* How it works + trust grid */}
      <section className="grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="steps-heading" className="space-y-4">
          <h2 id="steps-heading" className="text-2xl font-semibold text-ink">
            {t('home.steps.title')}
          </h2>
          <ol className="space-y-3">
            {PROCESS_STEPS.map((stepKey, index) => (
              <li
                key={stepKey}
                className="flex gap-4 rounded-card border border-line bg-surface p-5 shadow-card"
              >
                <span className="inline-flex size-9 shrink-0 items-center justify-center rounded-pill bg-chrome font-mono text-sm font-medium text-paper">
                  {index + 1}
                </span>
                <div>
                  <h3 className="text-base font-semibold text-ink">
                    {t(`home.steps.${stepKey}.title`)}
                  </h3>
                  <p className="mt-1 text-sm text-ink-muted">{t(`home.steps.${stepKey}.body`)}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="trust-heading" className="space-y-4">
          <h2 id="trust-heading" className="text-2xl font-semibold text-ink">
            {t('home.trust.title')}
          </h2>
          <div className="grid gap-3 sm:grid-cols-2">
            {TRUST_ITEMS.map((item) => (
              <div key={item} className="rounded-card border border-line bg-surface p-5 shadow-card">
                <TrustIcon path={TRUST_PATHS[item]} />
                <h3 className="mt-3 text-base font-semibold text-ink">
                  {t(`home.trust.${item}.title`)}
                </h3>
                <p className="mt-1 text-sm text-ink-muted">{t(`home.trust.${item}.body`)}</p>
              </div>
            ))}
          </div>
        </section>
      </section>

      {/* Full-card link targets */}
      <section aria-labelledby="links-heading" className="space-y-4">
        <h2 id="links-heading" className="text-2xl font-semibold text-ink">
          {t('home.links.title')}
        </h2>
        <div className="grid gap-4 sm:grid-cols-3">
          {LINK_CARDS.map((card) => (
            <Link
              key={card.to}
              to={card.to}
              className="group flex flex-col justify-between rounded-card border border-line bg-surface p-5 shadow-card transition-colors hover:border-brand hover:bg-mint-soft"
            >
              <div>
                <h3 className="text-base font-semibold text-ink group-hover:text-brand">
                  {t(card.titleKey)}
                </h3>
                <p className="mt-1.5 text-sm text-ink-muted">{t(card.bodyKey)}</p>
              </div>
              <span
                aria-hidden="true"
                className="mt-4 inline-flex items-center text-sm font-semibold text-brand"
              >
                {t('home.preview.stepArrow')}
              </span>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
