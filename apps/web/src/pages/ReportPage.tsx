import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../api/client';
import type {
  ApiKeyedMessage,
  ApiRecoursePath,
  ApiWarranty,
  SchemaFeature,
} from '../api/types';
import { StatusBadge } from '../components/status/StatusBadge';
import { DataChart, type DataChartRow } from '../components/ui/DataChart';
import { deriveStatus, messageParams, percent } from '../domain/liveStatus';
import { useLiveReport, type LiveReport } from '../state/liveReport';

const TABS = ['decision', 'why', 'paths', 'warranty', 'audit'] as const;
type ReportTab = (typeof TABS)[number];

const HASH_SHORT_LENGTH = 12; // enough to recognise a hash on screen; the audit tab shows it in full

function RiskGauge({ risk, threshold }: { risk: number; threshold: number }) {
  const { t } = useTranslation();
  const riskPoints = Math.max(0, Math.min(100, percent(risk)));
  const bar = Math.max(0, Math.min(100, percent(threshold)));
  const safer = riskPoints <= bar;
  const description = t('report.gauge.aria', { risk: riskPoints, bar });

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm font-semibold text-ink">
          {t('report.gauge.title', { risk: riskPoints, bar })}
        </p>
        <span
          className={`rounded-pill px-2.5 py-1 text-xs font-semibold ${
            safer ? 'bg-mint text-on-mint' : 'bg-status-review-bg text-status-review-fg'
          }`}
        >
          {safer ? t('report.gauge.safer') : t('report.gauge.above')}
        </span>
      </div>
      <div
        role="img"
        aria-label={description}
        className="relative mx-1 h-3 rounded-pill bg-chart-track"
      >
        <div
          className={`absolute inset-y-0 left-0 rounded-pill transition-[width] duration-300 ease-out motion-reduce:transition-none ${safer ? 'bg-brand' : 'bg-amber'}`}
          style={{ width: `${riskPoints}%` }}
        />
        <span
          aria-hidden="true"
          className="absolute -top-1.5 h-6 w-0.5 -translate-x-1/2 bg-ink"
          style={{ left: `${bar}%` }}
        />
        <span
          aria-hidden="true"
          className={`absolute -top-1 h-5 w-1.5 -translate-x-1/2 rounded-pill ${
            safer ? 'bg-brand' : 'bg-amber'
          }`}
          style={{ left: `${riskPoints}%` }}
        />
      </div>
      <div className="flex justify-between text-xs text-ink-subtle">
        <span>{t('report.gauge.legendSafer')}</span>
        <span>{t('report.gauge.legendRisk')}</span>
      </div>
      <p className="sr-only">{description}</p>
    </div>
  );
}

function EmptyReport() {
  const { t } = useTranslation();
  return (
    <div className="mx-auto max-w-2xl space-y-4 py-10">
      <div className="rounded-card border border-line bg-surface p-5">
        <h1 className="text-xl font-semibold text-ink">{t('report.empty.title')}</h1>
        <p className="mt-2 text-sm text-ink-muted">{t('report.empty.body')}</p>
      </div>
      <Link
        to="/check"
        className="inline-flex min-h-11 items-center rounded-control bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand-strong"
      >
        {t('report.error.backToCheck')}
      </Link>
    </div>
  );
}

function WarrantyPanel({ warranty }: { warranty: ApiWarranty | null | undefined }) {
  const { t } = useTranslation();
  if (!warranty) {
    return <p className="text-sm text-ink-muted">{t('report.warranty.pending')}</p>;
  }
  return (
    <div className="rounded-control border border-brand/30 bg-mint-soft p-4">
      <h3 className="text-base font-semibold text-ink">
        {t('report.warranty.headline', {
          percent: percent(warranty.value),
          low: percent(warranty.ci_low),
          high: percent(warranty.ci_high),
        })}
      </h3>
      <p className="mt-1 text-sm text-ink-muted">{t('report.warranty.explainer')}</p>
      <p className="mt-2 text-xs font-medium text-ink-subtle">
        {t('report.warranty.details', {
          models: warranty.n_models,
          copies: warranty.n_noise,
          shift: percent(warranty.model_shift_validity),
          noise: percent(warranty.noise_validity),
        })}
      </p>
    </div>
  );
}

export default function ReportPage() {
  const { t, i18n } = useTranslation();
  const report: LiveReport | null = useLiveReport();
  const [activeTab, setActiveTab] = useState<ReportTab>('decision');
  const [selectedIndex, setSelectedIndex] = useState(0);

  // Feature names are shown with their schema labels. If the schema cannot be read the report
  // still renders, with the raw feature names.
  const schemaQuery = useQuery({
    queryKey: ['schema'],
    queryFn: credPathApi.getSchema,
    retry: false,
  });
  const schemaFeatures = useMemo(() => {
    const map = new Map<string, SchemaFeature>();
    for (const feature of schemaQuery.data?.features ?? []) {
      map.set(feature.name, feature);
    }
    return map;
  }, [schemaQuery.data]);

  if (report === null) {
    return <EmptyReport />;
  }

  const { decision, explanation } = report.response;
  const recourse = report.recourse;
  const paths: ApiRecoursePath[] = recourse?.paths ?? [];
  const selectedPath = paths[Math.min(selectedIndex, Math.max(paths.length - 1, 0))];
  const status = deriveStatus(report);
  const isApproved = decision.decision === 'approved';
  const reviewReasons = decision.review_reason_keys ?? [];

  const featureLabel = (name: string): string => {
    const feature = schemaFeatures.get(name);
    return feature ? t(feature.label_key) : name;
  };

  /** Translate a keyed message; messages whose key has no text are skipped, never shown raw. */
  const messageText = (message: ApiKeyedMessage | null | undefined): string | null => {
    if (!message || !i18n.exists(message.key)) {
      return null;
    }
    const params = messageParams(message.key, message.params);
    if (typeof params.feature === 'string') {
      params.feature = featureLabel(params.feature);
    }
    return t(message.key, params);
  };

  const stepText = (path: ApiRecoursePath, index: number): string => {
    const step = path.steps[index];
    if (!step) {
      return '';
    }
    return (
      messageText(step.message) ??
      t('report.paths.stepFallback', {
        feature: featureLabel(step.feature),
        from: String(step.from),
        to: String(step.to),
      })
    );
  };

  const lowWarrantyMessage = recourse?.reason_keys?.find(
    (item) => item.key === 'recourse.status.low_warranty',
  );
  const isLowWarranty = recourse?.status === 'low_warranty';
  const lowWarrantyText = isLowWarranty
    ? (messageText(lowWarrantyMessage) ?? t('report.warranty.lowTargetFallback'))
    : null;
  const whyMessages = (recourse?.reason_keys ?? [])
    .filter((item) => item.key !== 'recourse.status.low_warranty')
    .map((item) => ({ key: item.key, text: messageText(item) }))
    .filter((item): item is { key: string; text: string } => item.text !== null);

  const attributionRows: DataChartRow[] = (explanation?.attributions ?? []).map((item) => ({
    id: item.feature,
    label: featureLabel(item.feature),
    value: item.value,
    formattedValue: item.value.toFixed(3),
    tone: item.value > 0 ? 'negative' : item.value < 0 ? 'positive' : 'neutral',
    detail: t(
      `report.reasons.direction.${item.value > 0 ? 'hurts' : item.value < 0 ? 'helps' : 'neutral'}`,
    ),
  }));

  const immutableFeatures = (schemaQuery.data?.features ?? []).filter(
    (feature) => feature.role === 'feature' && feature.mutability === 'immutable',
  );

  const pathSteps = (path: ApiRecoursePath) => (
    <ol className="space-y-3">
      {path.steps.map((step, index) => {
        const feature = schemaFeatures.get(step.feature);
        return (
          <li key={`${step.feature}-${index}`} className="flex gap-3">
            <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-pill bg-chrome font-mono text-xs font-medium text-paper">
              {index + 1}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold text-ink">{featureLabel(step.feature)}</p>
                {feature?.mutability === 'time_gated' ? (
                  <span className="rounded-pill bg-mint px-2 py-0.5 text-xs font-semibold text-on-mint">
                    {t('report.whatIf.timeline', { count: step.lead_time_months })}
                  </span>
                ) : null}
              </div>
              <p className="text-sm text-ink-muted">{stepText(path, index)}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );

  const roadmap = (path: ApiRecoursePath) => {
    const items = (path.roadmap ?? [])
      .map((milestone) => ({ months: milestone.months, text: messageText(milestone.message) }))
      .filter((item): item is { months: number; text: string } => item.text !== null);
    if (items.length === 0) {
      return null;
    }
    return (
      <div className="rounded-control border border-line bg-canvas p-4">
        <h3 className="text-sm font-semibold text-ink">{t('report.paths.roadmapTitle')}</h3>
        <ol className="mt-2 space-y-2 border-s-2 border-brand/40 ps-4 text-sm text-ink-muted">
          {items.map((item) => (
            <li key={item.months} className="relative">
              <span
                aria-hidden="true"
                className="absolute -start-[21px] top-1.5 size-2.5 rounded-pill bg-brand"
              />
              {item.text}
            </li>
          ))}
        </ol>
      </div>
    );
  };

  const pathFacts = (path: ApiRecoursePath) => (
    <ul className="space-y-1 text-sm text-ink-muted">
      <li>{t('report.paths.months', { count: path.lead_time_months })}</li>
      <li>{t('report.paths.cost', { cost: path.cost })}</li>
      <li>{t('report.paths.predictedRisk', { risk: percent(path.predicted_risk) })}</li>
    </ul>
  );

  const notAvailable = (
    <div role="note" className="rounded-control border border-line bg-canvas p-4 text-sm">
      <p className="font-semibold text-ink">{t('report.unavailable.title')}</p>
      <ul className="mt-1 list-disc space-y-1 ps-5 text-ink-muted">
        <li>{t('report.unavailable.whatIf')}</li>
        <li>{t('report.unavailable.review')}</li>
      </ul>
    </div>
  );

  const nextStepsState = (
    <>
      {isApproved ? (
        <p className="rounded-control border border-line bg-canvas p-4 text-sm text-ink-muted">
          {t('report.paths.approved')}
        </p>
      ) : report.recourseFailed ? (
        <p
          role="alert"
          className="rounded-control border border-status-review-border bg-status-review-bg p-4 text-sm font-medium text-status-review-fg"
        >
          {t('report.paths.recourseFailed')}
        </p>
      ) : paths.length === 0 ? (
        <p className="rounded-control border border-line bg-canvas p-4 text-sm text-ink-muted">
          {t('report.paths.empty')}
        </p>
      ) : null}
    </>
  );

  const tabPanel = (tab: ReportTab) => {
    if (tab === 'decision') {
      return (
        <div className="grid gap-6 lg:grid-cols-2">
          <section
            aria-labelledby="decision-card-heading"
            className="space-y-5 rounded-card border border-line bg-surface p-5 shadow-card sm:p-6"
          >
            <h2 id="decision-card-heading" className="sr-only">
              {t('report.decisionCard.title')}
            </h2>
            <div
              className={`rounded-control border p-4 ${
                status === 'rejected_with_path'
                  ? 'border-status-rejected-with-path-border bg-status-rejected-with-path-bg text-status-rejected-with-path-fg'
                  : status === 'review'
                    ? 'border-status-review-border bg-status-review-bg text-status-review-fg'
                    : status === 'rejected_no_path' || status === null
                      ? 'border-status-rejected-no-path-border bg-status-rejected-no-path-bg text-status-rejected-no-path-fg'
                      : 'border-status-approved-verified-border bg-status-approved-verified-bg text-status-approved-verified-fg'
              }`}
            >
              <div className="flex flex-wrap items-center gap-3">
                {status ? (
                  <>
                    <StatusBadge status={status} />
                    <h3 className="text-xl font-semibold text-ink">
                      {t(`status.${status}.description`)}
                    </h3>
                  </>
                ) : (
                  <h3 className="text-xl font-semibold text-ink">
                    {t('report.decisionCard.rejectedUnknown')}
                  </h3>
                )}
              </div>
              <p className="mt-2 text-sm">{t('report.decisionCard.summaryNote')}</p>
              {reviewReasons.length > 0 ? (
                <div className="mt-3 space-y-2">
                  {reviewReasons.map((message) => {
                    const text = messageText(message);
                    return text ? (
                      <p
                        key={message.key}
                        role="note"
                        className="rounded-control border border-status-review-border bg-surface px-3 py-2 text-sm font-medium text-status-review-fg"
                      >
                        {text}
                      </p>
                    ) : null;
                  })}
                </div>
              ) : null}
            </div>

            <RiskGauge risk={decision.risk} threshold={decision.approval_threshold} />

            <div>
              <h3 className="text-lg font-semibold text-ink">{t('report.reasons.title')}</h3>
              {attributionRows.length > 0 ? (
                <ul className="mt-3 space-y-3">
                  {attributionRows.slice(0, 4).map((row) => (
                    <li key={row.id} className="rounded-control bg-canvas p-3">
                      <div className="flex flex-wrap items-baseline justify-between gap-2">
                        <span className="text-sm font-semibold text-ink">{row.label}</span>
                        <span className="text-xs font-semibold text-ink-muted">{row.detail}</span>
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-sm text-ink-muted">{t('report.reasons.unavailable')}</p>
              )}
            </div>
          </section>

          <section
            aria-labelledby="path-card-heading"
            className="space-y-5 rounded-card border border-line bg-surface p-5 shadow-card sm:p-6"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 id="path-card-heading" className="text-lg font-semibold text-ink">
                  {t('report.paths.title')}
                </h2>
                <p className="mt-1 text-sm text-ink-muted">{t('report.paths.subtitle')}</p>
              </div>
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex min-h-11 items-center rounded-control border border-line-strong bg-surface px-4 text-sm font-semibold text-ink hover:bg-canvas cp-no-print"
              >
                {t('report.print')}
              </button>
            </div>

            {lowWarrantyText ? (
              <div
                role="status"
                className="rounded-control border border-status-review-border bg-status-review-bg p-3 text-sm font-medium text-status-review-fg"
              >
                {lowWarrantyText}
              </div>
            ) : null}

            {nextStepsState}

            {selectedPath ? (
              <div className="space-y-5">
                {paths.length > 1 ? (
                  <div
                    role="group"
                    aria-label={t('report.paths.selectorLabel')}
                    className="flex flex-wrap gap-2"
                  >
                    {paths.slice(0, 3).map((path, index) => (
                      <button
                        key={`path-${index}`}
                        type="button"
                        aria-pressed={selectedPath === path}
                        onClick={() => setSelectedIndex(index)}
                        className={`inline-flex min-h-11 flex-col items-start justify-center rounded-control border px-3 text-left text-sm ${
                          selectedPath === path
                            ? 'border-brand bg-mint text-on-mint'
                            : 'border-line bg-canvas text-ink-muted hover:border-brand'
                        }`}
                      >
                        <span className="font-semibold">
                          {t('report.paths.pathLabel', { letter: String.fromCharCode(65 + index) })}
                        </span>
                        <span className="text-xs">
                          {t('report.paths.months', { count: path.lead_time_months })}
                        </span>
                      </button>
                    ))}
                  </div>
                ) : null}

                {pathSteps(selectedPath)}
                {pathFacts(selectedPath)}
                {roadmap(selectedPath)}
                <WarrantyPanel warranty={selectedPath.warranty} />
              </div>
            ) : null}

            {!isApproved ? notAvailable : null}

            {immutableFeatures.length > 0 && !isApproved ? (
              <details className="rounded-control border border-line bg-canvas p-3">
                <summary className="inline-flex min-h-11 cursor-pointer items-center text-sm font-semibold text-ink-muted">
                  {t('report.whatIf.immutableTitle')}
                </summary>
                <ul className="mt-2 list-disc space-y-1 ps-5 text-sm text-ink-muted">
                  {immutableFeatures.slice(0, 6).map((feature) => (
                    <li key={feature.name}>{t(feature.label_key)}</li>
                  ))}
                </ul>
              </details>
            ) : null}
          </section>
        </div>
      );
    }

    if (tab === 'why') {
      return attributionRows.length > 0 ? (
        <DataChart
          title={t('report.reasons.chartTitle')}
          summary={t('report.reasons.chartSummary')}
          caption={t('report.reasons.tableCaption')}
          valueColumnLabel={t('report.reasons.impactColumn')}
          detailColumnLabel={t('report.reasons.directionColumn')}
          rows={attributionRows}
        />
      ) : (
        <section className="space-y-3">
          <h2 className="text-xl font-semibold text-ink">{t('report.reasons.title')}</h2>
          <p className="rounded-card border border-line bg-surface p-4 text-sm text-ink-muted">
            {t('report.reasons.unavailable')}
          </p>
        </section>
      );
    }

    if (tab === 'paths') {
      return (
        <section className="space-y-4">
          <h2 className="text-xl font-semibold text-ink">{t('report.paths.title')}</h2>
          <p className="text-sm text-ink-muted">{t('report.paths.subtitle')}</p>
          {nextStepsState}
          {paths.length > 0 ? (
            <div className="grid gap-4 lg:grid-cols-3">
              {paths.map((path, index) => (
                <section
                  key={`path-card-${index}`}
                  className="flex flex-col justify-between gap-4 rounded-card border border-line bg-surface p-5 shadow-card"
                >
                  <div className="space-y-3">
                    <h3 className="text-base font-semibold text-ink">
                      {t('report.paths.pathLabel', { letter: String.fromCharCode(65 + index) })}
                    </h3>
                    {pathFacts(path)}
                    <div className="border-t border-line pt-3">{pathSteps(path)}</div>
                  </div>
                </section>
              ))}
            </div>
          ) : null}
          {whyMessages.length > 0 ? (
            <div className="rounded-card border border-line bg-surface p-5">
              <h3 className="text-base font-semibold text-ink">{t('report.paths.whyTitle')}</h3>
              <ul className="mt-2 list-disc space-y-1 ps-5 text-sm text-ink-muted">
                {whyMessages.map((item) => (
                  <li key={item.key}>{item.text}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {!isApproved ? notAvailable : null}
        </section>
      );
    }

    if (tab === 'warranty') {
      return (
        <section className="space-y-4">
          <h2 className="text-xl font-semibold text-ink">{t('report.warranty.title')}</h2>
          <p className="max-w-3xl text-sm text-ink-muted">{t('report.warranty.explainer')}</p>
          {lowWarrantyText ? (
            <div
              role="status"
              className="rounded-control border border-status-review-border bg-status-review-bg p-3 text-sm font-medium text-status-review-fg"
            >
              {lowWarrantyText}
            </div>
          ) : null}
          {paths.length === 0 ? (
            <p className="rounded-card border border-line bg-surface p-4 text-sm text-ink-muted">
              {t('report.warranty.noPath')}
            </p>
          ) : (
            <ul className="grid gap-4 md:grid-cols-2">
              {paths.map((path, index) => (
                <li
                  key={`warranty-${index}`}
                  className="space-y-3 rounded-card border border-line bg-surface p-5 shadow-card"
                >
                  <h3 className="text-base font-semibold text-ink">
                    {t('report.paths.pathLabel', { letter: String.fromCharCode(65 + index) })}
                  </h3>
                  <p className="text-sm text-ink-muted">
                    {t('report.warranty.perPath', {
                      months: path.lead_time_months,
                      steps: path.steps.length,
                    })}
                  </p>
                  <WarrantyPanel warranty={path.warranty} />
                </li>
              ))}
            </ul>
          )}
        </section>
      );
    }

    return (
      <section className="space-y-4">
        <h2 className="text-xl font-semibold text-ink">{t('report.audit.title')}</h2>
        <p className="max-w-3xl text-sm text-ink-muted">{t('report.audit.bodyLive')}</p>
        <dl className="grid gap-3 rounded-card border border-line bg-surface p-5 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.inputHash')}
            </dt>
            <dd className="mt-0.5 break-all font-mono text-ink">{decision.input_hash}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.modelVersion')}
            </dt>
            <dd className="mt-0.5 font-mono text-ink">{decision.provenance.model_version}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.bundleHash')}
            </dt>
            <dd className="mt-0.5 break-all font-mono text-ink">
              {decision.provenance.bundle_hash}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.configHash')}
            </dt>
            <dd className="mt-0.5 break-all font-mono text-ink">
              {decision.provenance.config_hash}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.provenanceTime')}
            </dt>
            <dd className="mt-0.5 font-mono text-ink">{decision.provenance.created_at}</dd>
          </div>
          {status ? (
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
                {t('report.audit.status')}
              </dt>
              <dd className="mt-1">
                <StatusBadge status={status} />
              </dd>
            </div>
          ) : null}
        </dl>
      </section>
    );
  };

  return (
    <article className="mx-auto max-w-[var(--cp-container-max)] space-y-6 py-8 sm:py-12">
      <header className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-[0.06em] text-ink-subtle">
          {t('report.eyebrowLive', { bundle: decision.provenance.bundle_hash.slice(0, HASH_SHORT_LENGTH) })}
        </p>
        <h1 className="text-2xl font-bold tracking-[-0.025em] text-ink sm:text-3xl">
          {t('report.title')}
        </h1>
      </header>

      <div
        role="tablist"
        aria-label={t('report.tabs.label')}
        className="flex gap-1 overflow-x-auto border-b border-line"
      >
        {TABS.map((tab, index) => {
          const selected = activeTab === tab;
          return (
            <button
              key={tab}
              id={`report-tab-${tab}`}
              role="tab"
              type="button"
              aria-selected={selected}
              aria-controls={`report-panel-${tab}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => setActiveTab(tab)}
              onKeyDown={(event) => {
                if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') {
                  return;
                }
                event.preventDefault();
                const direction = event.key === 'ArrowRight' ? 1 : -1;
                const nextIndex = (index + direction + TABS.length) % TABS.length;
                const nextTab = TABS[nextIndex];
                setActiveTab(nextTab);
                document.getElementById(`report-tab-${nextTab}`)?.focus();
              }}
              className={`inline-flex min-h-11 shrink-0 items-center border-b-2 px-4 text-sm font-semibold transition-colors ${
                selected
                  ? 'border-brand text-brand'
                  : 'border-transparent text-ink-muted hover:border-line-strong hover:text-ink'
              }`}
            >
              {t(`report.tabs.${tab}`)}
            </button>
          );
        })}
      </div>

      <div
        id={`report-panel-${activeTab}`}
        role="tabpanel"
        aria-labelledby={`report-tab-${activeTab}`}
        tabIndex={0}
      >
        {tabPanel(activeTab)}
      </div>
    </article>
  );
}
