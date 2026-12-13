import { useMutation, useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../api/client';
import { loadRecordedDemo } from '../api/recordedDemo';
import type { DecisionReport, FieldValue, RecoursePath, SchemaFeature } from '../api/types';
import { StatusBadge } from '../components/status/StatusBadge';
import { DataChart, type DataChartRow } from '../components/ui/DataChart';
import { RecordedOutputBadge } from '../components/ui/RecordedOutputBadge';
import { WarrantyBadge } from '../components/ui/WarrantyBadge';

const WHAT_IF_DEBOUNCE_MS = 350;

const TABS = ['decision', 'why', 'paths', 'warranty', 'audit'] as const;
type ReportTab = (typeof TABS)[number];

function RiskGauge({ score, threshold }: { score: number; threshold: number }) {
  const { t } = useTranslation();
  const risk = Math.max(0, Math.min(100, Math.round((1 - score) * 100)));
  const bar = Math.max(0, Math.min(100, Math.round((1 - threshold) * 100)));
  const safer = risk <= bar;
  const description = t('report.gauge.aria', { risk, bar });

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm font-semibold text-ink">
          {t('report.gauge.title', { risk, bar })}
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
          style={{ width: `${risk}%` }}
        />
        <span
          aria-hidden="true"
          className="absolute -top-1.5 h-6 w-0.5 -translate-x-1/2 bg-ink transition-[left] duration-300 ease-out motion-reduce:transition-none"
          style={{ left: `${bar}%` }}
        />
        <span
          aria-hidden="true"
          className={`absolute -top-1 h-5 w-1.5 -translate-x-1/2 rounded-pill transition-[left] duration-300 ease-out motion-reduce:transition-none ${
            safer ? 'bg-brand' : 'bg-amber'
          }`}
          style={{ left: `${risk}%` }}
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

function useSelectedPath(paths: RecoursePath[]) {
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    if (paths.length === 0) {
      setSelectedId(null);
      return;
    }
    if (!selectedId || !paths.some((path) => path.id === selectedId)) {
      setSelectedId(paths[0]?.id ?? null);
    }
  }, [paths, selectedId]);

  const selected = paths.find((path) => path.id === selectedId) ?? paths[0];
  return { selected, selectedId: selected?.id ?? null, setSelectedId };
}

function buildRoadmapMilestones(path: RecoursePath) {
  const countsByMonth = new Map<number, number>();
  for (const step of path.steps) {
    const rawMonths = step.action_params?.months;
    const month =
      typeof rawMonths === 'number' && Number.isFinite(rawMonths) && rawMonths >= 0
        ? rawMonths
        : path.estimated_months;
    countsByMonth.set(month, (countsByMonth.get(month) ?? 0) + 1);
  }
  const sortedMonths = Array.from(countsByMonth.keys()).sort((a, b) => a - b);
  let cumulative = 0;
  return sortedMonths.map((months) => {
    cumulative += countsByMonth.get(months) ?? 0;
    return { months, n_steps: cumulative };
  });
}

function ReportLoadingSkeleton() {
  const { t } = useTranslation();
  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      aria-label={t('common.loading')}
      className="mx-auto max-w-[var(--cp-container-max)] space-y-6 py-8 sm:py-12"
    >
      <span className="sr-only">{t('common.loading')}</span>
      <div className="space-y-2">
        <div className="cp-skeleton motion-reduce:animate-none h-4 w-40 rounded-control bg-surface-subtle" />
        <div className="cp-skeleton motion-reduce:animate-none h-8 w-72 rounded-control bg-surface-subtle" />
      </div>
      <div className="flex gap-2 border-b border-line pb-2">
        {[1, 2, 3, 4, 5].map((item) => (
          <div key={item} className="cp-skeleton motion-reduce:animate-none h-9 w-24 rounded-control bg-surface-subtle" />
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="cp-skeleton motion-reduce:animate-none h-80 rounded-card border border-line bg-surface p-6" />
        <div className="cp-skeleton motion-reduce:animate-none h-80 rounded-card border border-line bg-surface p-6" />
      </div>
    </div>
  );
}

export default function ReportPage() {
  const { id = '' } = useParams();
  const { t } = useTranslation();

  const reportQuery = useQuery({
    queryKey: ['decision', id],
    queryFn: () => credPathApi.getDecision(id),
    enabled: Boolean(id),
  });

  const recordedDemoQuery = useQuery({
    queryKey: ['recorded-demo'],
    queryFn: loadRecordedDemo,
    enabled: Boolean(id) && reportQuery.isError,
  });

  const recordedBundle = recordedDemoQuery.data ?? null;
  const recordedMatch = recordedBundle?.cases.find((item) => item.decision.id === id);
  const isRecordedFallback = Boolean(reportQuery.isError && recordedMatch);

  const schemaQuery = useQuery({
    queryKey: ['schema'],
    queryFn: credPathApi.getSchema,
  });

  const [activeTab, setActiveTab] = useState<ReportTab>('decision');
  const [whatIfValues, setWhatIfValues] = useState<Record<string, FieldValue>>({});
  const [whatIfReport, setWhatIfReport] = useState<DecisionReport | null>(null);
  const [reviewReport, setReviewReport] = useState<DecisionReport | null>(null);
  const [liveMessage, setLiveMessage] = useState<string>('');
  const debounceRef = useRef<number | undefined>(undefined);

  const activeReport = reviewReport ?? whatIfReport ?? reportQuery.data ?? recordedMatch?.decision;
  const paths = activeReport?.recourse_paths ?? [];
  const { selected: selectedPath, selectedId: selectedPathId, setSelectedId } =
    useSelectedPath(paths);

  useEffect(() => {
    if (activeReport) {
      setWhatIfValues(activeReport.inputs);
      const anyVerifying = activeReport.recourse_paths.some(
        (path) => path.verification_status === 'verifying',
      );
      if (anyVerifying) {
        setLiveMessage(t('report.progress.verifying'));
      }
    }
  }, [activeReport, t]);

  const whatIfMutation = useMutation({
    mutationFn: (overrides: Record<string, FieldValue>) => credPathApi.whatIfDecision(id, overrides),
    onMutate: () => {
      setLiveMessage(t('report.progress.whatIfUpdating'));
    },
    onSuccess: (updated) => {
      setWhatIfReport(updated);
      setLiveMessage(
        t('report.progress.whatIfUpdated', {
          status: t(`status.${updated.status}.label`),
        }),
      );
    },
    onError: () => {
      setLiveMessage(t('report.whatIf.error'));
    },
  });

  const reviewMutation = useMutation({
    mutationFn: () => credPathApi.requestReview(id),
    onMutate: () => {
      setLiveMessage(t('report.progress.reviewSubmitting'));
    },
    onSuccess: (updated) => {
      setReviewReport(updated);
      setLiveMessage(t('report.progress.reviewSubmitted'));
    },
    onError: () => {
      setLiveMessage(t('report.review.error'));
    },
  });

  useEffect(() => {
    return () => {
      window.clearTimeout(debounceRef.current);
    };
  }, []);

  const schemaFeatures = useMemo(() => {
    const map = new Map<string, SchemaFeature>();
    for (const feature of schemaQuery.data?.features ?? []) {
      map.set(feature.name, feature);
    }
    return map;
  }, [schemaQuery.data]);

  const handleControlChange = (feature: SchemaFeature, nextValue: FieldValue) => {
    const nextOverrides = { ...whatIfValues, [feature.name]: nextValue };
    setWhatIfValues(nextOverrides);
    window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      whatIfMutation.mutate(nextOverrides);
    }, WHAT_IF_DEBOUNCE_MS);
  };

  if (reportQuery.isLoading) {
    return <ReportLoadingSkeleton />;
  }

  if ((reportQuery.isError && !isRecordedFallback && !recordedDemoQuery.isLoading) || !activeReport) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 py-10">
        <div
          role="alert"
          className="rounded-card border border-status-rejected-no-path-border bg-status-rejected-no-path-bg p-4 text-status-rejected-no-path-fg"
        >
          <h1 className="text-lg font-semibold">{t('report.error.title')}</h1>
          <p className="mt-1 text-sm">{t('report.error.body')}</p>
        </div>
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => {
              void reportQuery.refetch();
            }}
            className="inline-flex min-h-11 items-center rounded-control border border-line-strong bg-surface px-4 text-sm font-semibold text-ink"
          >
            {t('common.retry')}
          </button>
          <Link
            to="/check"
            className="inline-flex min-h-11 items-center rounded-control bg-brand px-4 text-sm font-semibold text-on-brand"
          >
            {t('report.error.backToCheck')}
          </Link>
        </div>
      </div>
    );
  }

  const reasonRows: DataChartRow[] = activeReport.reasons.map((reason) => ({
    id: reason.feature,
    label: t(reason.label_key),
    value: reason.impact,
    formattedValue: `${reason.display_value} (${t(`report.reasons.direction.${reason.direction}`)})`,
    tone:
      reason.direction === 'helps'
        ? 'positive'
        : reason.direction === 'hurts'
          ? 'negative'
          : 'neutral',
    detail: t(reason.plain_text_key, reason.plain_text_params ?? {}),
  }));

  const warrantyPercent = selectedPath ? Math.round(selectedPath.warranty_score * 100) : undefined;
  const warrantyLow =
    selectedPath?.warranty_ci !== undefined ? Math.round(selectedPath.warranty_ci[0] * 100) : undefined;
  const warrantyHigh =
    selectedPath?.warranty_ci !== undefined
      ? Math.round(selectedPath.warranty_ci[1] * 100)
      : undefined;

  const lowWarrantyReason = activeReport.recourse_reason_keys?.find(
    (item) => item.key === 'recourse.status.low_warranty',
  );
  const isLowWarranty =
    activeReport.recourse_status === 'low_warranty' || Boolean(lowWarrantyReason);
  const lowWarrantyMessage = lowWarrantyReason
    ? t(lowWarrantyReason.key, lowWarrantyReason.params ?? {})
    : t('report.warranty.lowTargetFallback');

  const immutableFeatures = (schemaQuery.data?.features ?? []).filter(
    (feature) => feature.role === 'feature' && feature.mutability === 'immutable',
  );

  const renderPathControl = (featureName: string, stepIndex: number) => {
    const feature = schemaFeatures.get(featureName);
    if (!feature) {
      return null;
    }
    const controlId = `path-${selectedPathId ?? 'none'}-${stepIndex}-${feature.name}`;
    const current = whatIfValues[feature.name];

    if (feature.type === 'numeric' && feature.bounds && feature.mutability !== 'immutable') {
      const value = typeof current === 'number' ? current : feature.bounds.min;
      const step = feature.step ?? 1;
      const min = feature.bounds.min;
      const max = feature.bounds.max;
      const featureLabel = t(feature.label_key);
      const clampNumeric = (next: number) => Math.min(max, Math.max(min, next));

      return (
        <div className="mt-2 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              aria-label={t('report.whatIf.decrease', { label: featureLabel })}
              disabled={value <= min}
              onClick={() => handleControlChange(feature, clampNumeric(value - step))}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-control border border-line-strong bg-surface px-3 text-base font-semibold text-ink transition-colors hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-50"
            >
              -
            </button>
            <input
              id={controlId}
              type="range"
              aria-label={featureLabel}
              min={min}
              max={max}
              step={step}
              value={value}
              onChange={(event) => handleControlChange(feature, Number(event.target.value))}
              className="min-h-11 min-w-[8rem] flex-1 cursor-pointer accent-brand"
            />
            <button
              type="button"
              aria-label={t('report.whatIf.increase', { label: featureLabel })}
              disabled={value >= max}
              onClick={() => handleControlChange(feature, clampNumeric(value + step))}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-control border border-line-strong bg-surface px-3 text-base font-semibold text-ink transition-colors hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-50"
            >
              +
            </button>
            <input
              type="number"
              aria-label={t('report.whatIf.numericLabel', { label: featureLabel })}
              min={min}
              max={max}
              step={step}
              value={value}
              onChange={(event) => {
                const parsed = Number(event.target.value);
                if (!Number.isNaN(parsed)) {
                  handleControlChange(feature, clampNumeric(parsed));
                }
              }}
              className="min-h-11 w-24 rounded-control border border-line-strong bg-surface px-3 font-mono text-sm tabular-nums text-ink"
            />
          </div>
          <div className="flex justify-between font-mono text-xs tabular-nums text-ink-subtle">
            <span>{min}</span>
            <span className="font-semibold text-brand">{value}</span>
            <span>{max}</span>
          </div>
        </div>
      );
    }

    if (feature.type === 'binary') {
      return (
        <label htmlFor={controlId} className="mt-2 inline-flex min-h-11 items-center gap-2 text-sm">
          <input
            id={controlId}
            type="checkbox"
            checked={Boolean(current)}
            onChange={(event) => handleControlChange(feature, event.target.checked)}
            className="size-5 accent-brand"
          />
          <span className="text-ink-muted">{t('report.whatIf.toggle')}</span>
        </label>
      );
    }

    if (feature.categories && feature.categories.length > 0) {
      return (
        <select
          id={controlId}
          aria-label={t(feature.label_key)}
          value={String(current ?? '')}
          onChange={(event) => {
            const raw = event.target.value;
            const matched = feature.categories?.find((category) => String(category) === raw);
            handleControlChange(feature, matched ?? raw);
          }}
          className="mt-2 block min-h-11 w-full rounded-control border border-line-strong bg-surface px-3 text-sm text-ink"
        >
          {feature.categories.map((category) => (
            <option key={String(category)} value={String(category)}>
              {String(category)}
            </option>
          ))}
        </select>
      );
    }

    return null;
  };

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
                activeReport.status === 'rejected_with_path'
                  ? 'border-status-rejected-with-path-border bg-status-rejected-with-path-bg text-status-rejected-with-path-fg'
                  : activeReport.status === 'review'
                    ? 'border-status-review-border bg-status-review-bg text-status-review-fg'
                    : 'border-status-approved-verified-border bg-status-approved-verified-bg text-status-approved-verified-fg'
              }`}
            >
              <div className="flex flex-wrap items-center gap-3">
                <StatusBadge status={activeReport.status} />
                {isRecordedFallback && recordedBundle ? (
                  <RecordedOutputBadge metadata={recordedBundle.metadata} />
                ) : null}
                <h3 className="text-xl font-semibold text-ink">
                  {t(activeReport.summary_key, activeReport.summary_params ?? {})}
                </h3>
              </div>
              <p className="mt-2 text-sm">{t('report.decisionCard.summaryNote')}</p>
              {activeReport.status === 'review' || activeReport.review_requested ? (
                <p
                  role="note"
                  className="mt-3 rounded-control border border-status-review-border bg-surface px-3 py-2 text-sm font-medium text-status-review-fg"
                >
                  {activeReport.reliability_note_key
                    ? t(activeReport.reliability_note_key)
                    : t('report.review.defaultNote')}
                </p>
              ) : null}
            </div>

            <RiskGauge score={activeReport.score} threshold={activeReport.threshold} />

            <div>
              <h3 className="text-lg font-semibold text-ink">{t('report.reasons.title')}</h3>
              <ul className="mt-3 space-y-3">
                {activeReport.reasons.slice(0, 4).map((reason) => (
                  <li key={reason.feature} className="rounded-control bg-canvas p-3">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <span className="text-sm font-semibold text-ink">{t(reason.label_key)}</span>
                      <span
                        className={`text-xs font-semibold ${
                          reason.direction === 'helps'
                            ? 'text-chart-positive'
                            : reason.direction === 'hurts'
                              ? 'text-chart-negative'
                              : 'text-ink-subtle'
                        }`}
                      >
                        {t(`report.reasons.direction.${reason.direction}`)}
                      </span>
                    </div>
                    <p className="mt-1 text-sm text-ink-muted">
                      {t(reason.plain_text_key, reason.plain_text_params ?? {})}
                    </p>
                  </li>
                ))}
              </ul>
            </div>

            <details className="rounded-control border border-line bg-canvas p-3">
              <summary className="inline-flex min-h-11 cursor-pointer items-center text-sm font-semibold text-brand">
                {t('report.reasons.dataTableToggle')}
              </summary>
              <table className="mt-2 w-full border-collapse text-left text-sm">
                <caption className="sr-only">{t('report.reasons.tableCaption')}</caption>
                <thead>
                  <tr className="border-b border-line text-xs uppercase tracking-wide text-ink-muted">
                    <th scope="col" className="py-2 pe-2">
                      {t('chart.factorColumn')}
                    </th>
                    <th scope="col" className="py-2 pe-2">
                      {t('report.reasons.impactColumn')}
                    </th>
                    <th scope="col" className="py-2">
                      {t('report.reasons.explanationColumn')}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {reasonRows.map((row) => (
                    <tr key={row.id} className="border-b border-line last:border-b-0">
                      <th scope="row" className="py-2 pe-2 font-medium text-ink">
                        {row.label}
                      </th>
                      <td className="py-2 pe-2 font-mono text-xs text-ink-muted">
                        {row.formattedValue}
                      </td>
                      <td className="py-2 text-ink-muted">{row.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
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

            {isLowWarranty ? (
              <div
                role="status"
                className="rounded-control border border-status-review-border bg-status-review-bg p-3 text-sm font-medium text-status-review-fg"
              >
                {lowWarrantyMessage}
              </div>
            ) : null}

            {paths.length === 0 ? (
              <p className="rounded-control border border-line bg-canvas p-4 text-sm text-ink-muted">
                {t('report.paths.empty')}
              </p>
            ) : (
              <>
                {paths.length > 1 ? (
                  <div role="group" aria-label={t('report.paths.selectorLabel')} className="flex flex-wrap gap-2">
                    {paths.slice(0, 3).map((path, index) => (
                      <button
                        key={path.id}
                        type="button"
                        aria-pressed={selectedPathId === path.id}
                        onClick={() => setSelectedId(path.id)}
                        className={`inline-flex min-h-11 flex-col items-start justify-center rounded-control border px-3 text-left text-sm ${
                          selectedPathId === path.id
                            ? 'border-brand bg-mint text-on-mint'
                            : 'border-line bg-canvas text-ink-muted hover:border-brand'
                        }`}
                      >
                        <span className="font-semibold">
                          {t('report.paths.pathLabel', { letter: String.fromCharCode(65 + index) })}
                        </span>
                        <span className="text-xs">
                          {t('report.paths.effortMeta', {
                            effort: t(`report.paths.effort.${path.effort_level}`),
                            months: t('report.paths.months', { count: path.estimated_months }),
                          })}
                        </span>
                      </button>
                    ))}
                  </div>
                ) : null}

                {selectedPath ? (
                  <div className="space-y-5">
                    <div>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className="text-base font-semibold text-ink">
                          {t(selectedPath.title_key)}
                        </h3>
                        <span className="rounded-pill bg-surface-subtle px-2.5 py-1 text-xs font-medium text-ink-muted">
                          {t('report.paths.months', { count: selectedPath.estimated_months })}
                        </span>
                      </div>
                      <p className="mt-1 text-sm text-ink-muted">
                        {t('report.whatIf.subtitle')}
                      </p>
                      {isRecordedFallback ? (
                        <p className="mt-2 text-xs font-medium text-status-review-fg">
                          {t('report.review.offlineNotice')}
                        </p>
                      ) : null}
                    </div>

                    <fieldset disabled={isRecordedFallback} className="disabled:opacity-60">
                    <ol className="space-y-4">
                      {selectedPath.steps.map((step, index) => {
                        const feature = schemaFeatures.get(step.feature);
                        return (
                          <li key={`${selectedPath.id}-${step.feature}`} className="flex gap-3">
                            <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-pill bg-chrome font-mono text-xs font-medium text-paper">
                              {index + 1}
                            </span>
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <p className="text-sm font-semibold text-ink">
                                  {t(step.label_key)}
                                </p>
                                {feature?.mutability === 'time_gated' ? (
                                  <span className="rounded-pill bg-mint px-2 py-0.5 text-xs font-semibold text-on-mint">
                                    {t('report.whatIf.timeline', {
                                      count: selectedPath.estimated_months,
                                    })}
                                  </span>
                                ) : null}
                              </div>
                              <p className="text-sm text-ink-muted">
                                {t(step.action_key, {
                                  from: step.from_value,
                                  to: step.to_value,
                                  ...(step.action_params ?? {}),
                                })}
                              </p>
                              {renderPathControl(step.feature, index)}
                            </div>
                          </li>
                        );
                      })}
                    </ol>
                    </fieldset>

                    {selectedPath.steps.length > 0 ? (
                      <div className="rounded-control border border-line bg-canvas p-4">
                        <h3 className="text-sm font-semibold text-ink">
                          {t('report.paths.roadmapTitle')}
                        </h3>
                        <ol className="mt-2 space-y-2 border-s-2 border-brand/40 ps-4 text-sm text-ink-muted">
                          {buildRoadmapMilestones(selectedPath).map((milestone) => (
                            <li key={milestone.months} className="relative">
                              <span
                                aria-hidden="true"
                                className="absolute -start-[21px] top-1.5 size-2.5 rounded-pill bg-brand"
                              />
                              {t('path.roadmap.milestone', {
                                months: milestone.months,
                                n_steps: milestone.n_steps,
                              })}
                            </li>
                          ))}
                        </ol>
                    </fieldset>
                      </div>
                    ) : null}

                    <div className="rounded-control border border-brand/30 bg-mint-soft p-4">
                      <div className="flex items-start gap-3">
                        <svg
                          aria-hidden="true"
                          viewBox="0 0 24 24"
                          className="mt-0.5 size-6 shrink-0 text-brand"
                          fill="none"
                        >
                          <path
                            d="M12 3.2 19 6v5.2c0 4.2-2.8 7.7-7 9.1-4.2-1.4-7-4.9-7-9.1V6l7-2.8Z"
                            stroke="currentColor"
                            strokeWidth="1.7"
                            strokeLinejoin="round"
                          />
                          <path
                            d="m8.7 11.8 2.4 2.4 4.6-4.8"
                            stroke="currentColor"
                            strokeWidth="1.7"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                        <div className="min-w-0">
                          <h3 className="text-base font-semibold text-ink">
                            {warrantyPercent !== undefined
                              ? warrantyLow !== undefined && warrantyHigh !== undefined
                                ? t('report.warranty.headline', {
                                    percent: warrantyPercent,
                                    low: warrantyLow,
                                    high: warrantyHigh,
                                  })
                                : t('report.warranty.headlineShort')
                              : t('report.warranty.pending')}
                          </h3>
                          <p className="mt-1 text-sm text-ink-muted">
                            {t('report.warranty.explainer')}
                          </p>
                          <div className="mt-3">
                            {selectedPath.verification_status === 'verifying' ? (
                              <p className="text-sm text-ink-muted">
                                {t('report.progress.verifying')}
                              </p>
                            ) : (
                              <WarrantyBadge
                                level={selectedPath.warranty_level}
                                score={selectedPath.warranty_score}
                                ci={selectedPath.warranty_ci}
                              />
                            )}
                          </div>
                          <p className="mt-2 text-xs font-medium text-ink-subtle">
                            {selectedPath.verification_status === 'verified'
                              ? t('report.warranty.stable')
                              : selectedPath.verification_status === 'verifying'
                                ? t('report.warranty.verifying')
                                : t('report.warranty.unavailable')}
                          </p>
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-col gap-3 border-t border-line pt-4 sm:flex-row">
                      <button
                        type="button"
                        disabled={isRecordedFallback || reviewMutation.isPending || activeReport.review_requested}
                        onClick={() => reviewMutation.mutate()}
                        className="inline-flex min-h-11 items-center justify-center rounded-control border border-line-strong bg-surface px-4 text-sm font-semibold text-ink hover:bg-canvas disabled:opacity-60 cp-no-print"
                      >
                        {activeReport.review_requested
                          ? t('report.review.confirmed')
                          : reviewMutation.isPending
                            ? t('report.progress.reviewSubmitting')
                            : t('report.review.cta')}
                      </button>
                      <button
                        type="button"
                        onClick={() => window.print()}
                        className="inline-flex min-h-11 items-center justify-center rounded-control bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand-strong cp-no-print"
                      >
                        {t('report.print')}
                      </button>
                    </div>
                  </div>
                ) : null}
              </>
            )}

            {immutableFeatures.length > 0 ? (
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
      return (
        <DataChart
          title={t('report.reasons.chartTitle')}
          summary={t('report.reasons.chartSummary')}
          caption={t('report.reasons.tableCaption')}
          valueColumnLabel={t('report.reasons.impactColumn')}
          detailColumnLabel={t('report.reasons.explanationColumn')}
          rows={reasonRows}
        />
      );
    }

    if (tab === 'paths') {
      return (
        <section className="space-y-4">
          <h2 className="text-xl font-semibold text-ink">{t('report.paths.title')}</h2>
          <p className="text-sm text-ink-muted">{t('report.paths.subtitle')}</p>
          {paths.length === 0 ? (
            <p className="rounded-card border border-line bg-surface p-4 text-sm text-ink-muted">
              {t('report.paths.empty')}
            </p>
          ) : (
            <div className="grid gap-4 lg:grid-cols-3">
              {paths.map((path, index) => (
                <section
                  key={path.id}
                  className="flex flex-col justify-between gap-4 rounded-card border border-line bg-surface p-5 shadow-card"
                >
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-base font-semibold text-ink">
                        {t('report.paths.pathLabel', {
                          letter: String.fromCharCode(65 + index),
                        })}
                      </h3>
                      <span className="rounded-pill bg-surface-subtle px-2.5 py-1 text-xs font-medium text-ink-muted">
                        {t('report.paths.months', { count: path.estimated_months })}
                      </span>
                    </div>
                    <p className="text-xs font-medium text-ink-subtle">
                      {t(`report.paths.effort.${path.effort_level}`)}
                    </p>
                    <ol className="space-y-2 border-t border-line pt-3 text-sm">
                      {path.steps.map((step) => (
                        <li key={`${path.id}-${step.feature}`} className="space-y-0.5">
                          <p className="font-medium text-ink">{t(step.label_key)}</p>
                          <p className="text-ink-muted">
                            {t(step.action_key, {
                              from: step.from_value,
                              to: step.to_value,
                              ...(step.action_params ?? {}),
                            })}
                          </p>
                        </li>
                      ))}
                    </ol>
                    </fieldset>
                  </div>
                  <div className="border-t border-line pt-3">
                    {path.verification_status === 'verifying' ? (
                      <p className="text-sm text-ink-muted">{t('report.progress.verifying')}</p>
                    ) : (
                      <WarrantyBadge
                        level={path.warranty_level}
                        score={path.warranty_score}
                        ci={path.warranty_ci}
                      />
                    )}
                  </div>
                </section>
              ))}
            </div>
          )}
        </section>
      );
    }

    if (tab === 'warranty') {
      return (
        <section className="space-y-4">
          <h2 className="text-xl font-semibold text-ink">{t('report.warranty.title')}</h2>
          <p className="max-w-3xl text-sm text-ink-muted">{t('report.warranty.explainer')}</p>
          {isLowWarranty ? (
            <div
              role="status"
              className="rounded-control border border-status-review-border bg-status-review-bg p-3 text-sm font-medium text-status-review-fg"
            >
              {lowWarrantyMessage}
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
                  key={path.id}
                  className="space-y-3 rounded-card border border-line bg-surface p-5 shadow-card"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-base font-semibold text-ink">
                      {t('report.paths.pathLabel', { letter: String.fromCharCode(65 + index) })}
                    </h3>
                    <WarrantyBadge
                      level={path.warranty_level}
                      score={path.warranty_score}
                      ci={path.warranty_ci}
                    />
                  </div>
                  <p className="text-sm text-ink-muted">
                    {t('report.warranty.perPath', {
                      months: path.estimated_months,
                      steps: path.steps.length,
                    })}
                  </p>
                  <p className="text-xs font-medium text-ink-subtle">
                    {path.verification_status === 'verified'
                      ? t('report.warranty.stable')
                      : path.verification_status === 'verifying'
                        ? t('report.warranty.verifying')
                        : t('report.warranty.unavailable')}
                  </p>
                </li>
              ))}
            </ul>
          )}
          <div className="rounded-card border border-line bg-surface p-5">
            <h3 className="text-base font-semibold text-ink">{t('report.review.title')}</h3>
            <p className="mt-1 text-sm text-ink-muted">
              {activeReport.reliability_note_key
                ? t(activeReport.reliability_note_key)
                : t('report.review.defaultNote')}
            </p>
          </div>
        </section>
      );
    }

    return (
      <section className="space-y-4">
        <h2 className="text-xl font-semibold text-ink">{t('report.audit.title')}</h2>
        <p className="max-w-3xl text-sm text-ink-muted">{t('report.audit.body')}</p>
        <dl className="grid gap-3 rounded-card border border-line bg-surface p-5 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.decisionId')}
            </dt>
            <dd className="mt-0.5 break-all font-mono text-ink">{activeReport.id}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.createdAt')}
            </dt>
            <dd className="mt-0.5 font-mono text-ink">{activeReport.created_at}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.status')}
            </dt>
            <dd className="mt-1">
              <StatusBadge status={activeReport.status} />
            </dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">
              {t('report.audit.review')}
            </dt>
            <dd className="mt-0.5 text-ink">
              {activeReport.review_requested ? t('report.review.confirmed') : t('report.audit.noReview')}
            </dd>
          </div>
        </dl>
      </section>
    );
  };

  return (
    <article className="mx-auto max-w-[var(--cp-container-max)] space-y-6 py-8 sm:py-12">
      <div aria-live="polite" className="sr-only">
        {liveMessage}
      </div>

      <header className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-[0.06em] text-ink-subtle">
          {t('report.eyebrow', { id: activeReport.id })}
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

      {whatIfMutation.isPending ? (
        <p className="text-sm text-ink-muted">{t('report.progress.whatIfUpdating')}</p>
      ) : null}
    </article>
  );
}
