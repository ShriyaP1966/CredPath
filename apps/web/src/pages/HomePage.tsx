import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../api/client';
import { CREDPATH_STATUSES, type CredPathStatus } from '../domain/status';
import { DEMO_FEASIBLE_REPORT } from '../data/demoSample';
import { StatusBadge } from '../components/status/StatusBadge';
import { LoadingSkeleton } from '../components/ui/LoadingSkeleton';
import { WarrantyBadge } from '../components/ui/WarrantyBadge';
import { TrustBentoGrid } from '../components/home/TrustBentoGrid';

const PROCESS_STEPS = ['one', 'two', 'three'] as const;
const STATUS_TOP_BORDER: Record<CredPathStatus, string> = {
  approved: 'border-t-status-approved-border',
  approved_verified: 'border-t-status-approved-verified-border',
  review: 'border-t-status-review-border',
  rejected_with_path: 'border-t-status-rejected-with-path-border',
  rejected_no_path: 'border-t-status-rejected-no-path-border',
};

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

  const isUsingDemoFallback =
    !samplesQuery.isLoading &&
    !previewQuery.isLoading &&
    (samplesQuery.isError || previewQuery.isError || !previewQuery.data);
  const activePreview = previewQuery.data ?? (isUsingDemoFallback ? DEMO_FEASIBLE_REPORT : undefined);
  const previewPath = activePreview?.recourse_paths[0];
  const warrantyPercent = previewPath ? Math.round(previewPath.warranty_score * 100) : undefined;
  const warrantyLow =
    previewPath?.warranty_ci !== undefined
      ? Math.round(previewPath.warranty_ci[0] * 100)
      : undefined;
  const warrantyHigh =
    previewPath?.warranty_ci !== undefined
      ? Math.round(previewPath.warranty_ci[1] * 100)
      : undefined;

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
    <div className="mx-auto max-w-[var(--cp-container-max)] space-y-[var(--cp-space-section)] py-[var(--cp-space-page-y)] sm:py-8">
      {/* Hero + live preview card */}
      <section aria-labelledby="hero-heading" className="grid gap-8 lg:grid-cols-12 lg:items-center">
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
            <span className="rounded-badge border border-line bg-surface-subtle px-2.5 py-1 text-xs font-semibold text-ink-muted">
              {isUsingDemoFallback ? t('shell.demoMode') : t('home.preview.liveBadge')}
            </span>
          </div>

          {samplesQuery.isLoading || previewQuery.isLoading ? (
            <LoadingSkeleton lines={3} className="mt-4" />
          ) : activePreview ? (
            <div className="mt-4 space-y-4">
              {previewPath ? (
                <div className="rounded-control border border-brand/30 bg-mint-soft p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-semibold uppercase tracking-[0.06em] text-brand">
                      {t('home.trust.warranty.title')}
                    </p>
                    <WarrantyBadge
                      level={previewPath.warranty_level}
                      score={previewPath.warranty_score}
                      ci={previewPath.warranty_ci}
                      infoOnly
                    />
                  </div>
                  <p className="mt-1 text-lg font-bold text-ink">
                    {warrantyPercent !== undefined &&
                    warrantyLow !== undefined &&
                    warrantyHigh !== undefined
                      ? t('home.preview.warranty', {
                          percent: warrantyPercent,
                          low: warrantyLow,
                          high: warrantyHigh,
                        })
                      : t('home.preview.warrantyPending')}
                  </p>
                  <p className="mt-1 text-sm text-ink-muted">{t('home.trust.warranty.body')}</p>
                </div>
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={activePreview.status} />
                <p className="text-sm text-ink-muted">
                  {t(activePreview.summary_key, activePreview.summary_params ?? {})}
                </p>
              </div>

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
                    {t('home.preview.pathCount', { count: activePreview.recourse_paths.length })}
                  </p>
                </div>
              ) : null}

              <p className="text-xs text-ink-subtle">{t('home.preview.sampleDisclaimer')}</p>

              {!isUsingDemoFallback ? (
                <Link
                  to={`/report/${encodeURIComponent(activePreview.id)}`}
                  className="inline-flex min-h-11 items-center text-sm font-semibold text-brand underline underline-offset-4"
                >
                  {t('home.preview.viewReport')}
                </Link>
              ) : (
                <Link
                  to="/demo"
                  className="inline-flex min-h-11 items-center text-sm font-semibold text-brand underline underline-offset-4"
                >
                  {t('home.preview.viewReport')}
                </Link>
              )}
            </div>
          ) : null}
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
              className={`flex flex-col gap-3 rounded-card border border-line border-t-[3px] ${STATUS_TOP_BORDER[status]} bg-surface p-4 shadow-card [box-shadow:var(--cp-card-top-highlight)]`}
            >
              <StatusBadge status={status} />
              <p className="text-sm text-ink-muted">{t(`status.${status}.description`)}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* How it works */}
      <section aria-labelledby="steps-heading" className="space-y-4">
        <h2 id="steps-heading" className="text-2xl font-semibold text-ink">
          {t('home.steps.title')}
        </h2>
        <ol className="grid gap-6 border-y border-line py-6 md:grid-cols-3 md:gap-0 md:divide-x md:divide-line">
          {PROCESS_STEPS.map((stepKey, index) => (
            <li
              key={stepKey}
              className="flex flex-col gap-2 md:px-6 md:first:ps-0 md:last:pe-0"
            >
              <span className="shrink-0 font-mono text-2xl font-bold tabular-nums text-brand">
                {String(index + 1).padStart(2, '0')}
              </span>
              <div className="min-w-0 space-y-1">
                <h3 className="text-base font-semibold text-ink">
                  {t(`home.steps.${stepKey}.title`)}
                </h3>
                <p className="text-sm text-ink-muted">{t(`home.steps.${stepKey}.body`)}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      {/* Built to be checked 3-card Bento Grid */}
      <TrustBentoGrid />
    </div>
  );
}
