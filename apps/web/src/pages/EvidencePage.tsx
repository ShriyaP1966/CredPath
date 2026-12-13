import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Accordion } from '../components/ui/Accordion';
import { DataChart, type DataChartRow } from '../components/ui/DataChart';
import { LoadingSkeleton } from '../components/ui/LoadingSkeleton';
import type { EvidenceData } from '../data/evidence';

/**
 * The evidence ships with the app as a static file of real evaluation numbers (copied from the
 * evaluation report), so this page makes no network request. It is loaded as its own chunk.
 */
async function loadEvidence(): Promise<EvidenceData> {
  const module = await import('../data/evidence.json');
  return module.default;
}

export default function EvidencePage() {
  const { t } = useTranslation();

  const evidenceQuery = useQuery({
    queryKey: ['evidence-static'],
    queryFn: loadEvidence,
    staleTime: Infinity,
  });

  const data = evidenceQuery.data;
  const charts = data?.charts ?? [];
  const chartItems = charts.map((chart) => {
    const rows: DataChartRow[] = chart.points.map((point) => {
      // Numbers are shown exactly as they appear in the report, never re-rounded.
      const ciText =
        point.ci_low !== undefined && point.ci_high !== undefined
          ? ` [${point.ci_low}, ${point.ci_high}]`
          : '';
      return {
        id: `${chart.id}-${point.label_key}`,
        label: t(point.label_key),
        value: point.value,
        formattedValue: `${point.value}${ciText}`,
        tone: 'neutral',
        detail:
          chart.sample_size === undefined
            ? t('evidence.sampleSizeNone')
            : t('evidence.sampleSize', { n: chart.sample_size }),
      };
    });
    return { chart, rows };
  });

  return (
    <article className="mx-auto max-w-[var(--cp-container-max)] space-y-8 py-8 sm:py-12">
      <header className="space-y-2">
        <p className="text-sm font-semibold uppercase tracking-wide text-brand">
          {t('evidence.eyebrow')}
        </p>
        <h1 className="text-3xl font-bold tracking-[-0.025em] text-ink">{t('evidence.title')}</h1>
        <p className="max-w-2xl text-base text-ink-muted">{t('evidence.intro')}</p>
        {data ? (
          <p className="max-w-2xl text-sm text-ink-muted">
            {t('evidence.provenance', {
              dataset: data.source.dataset_id,
              version: data.source.bundle_version,
              seed: data.source.seed,
              testRows: data.source.test_rows,
            })}
          </p>
        ) : null}
      </header>

      {evidenceQuery.isLoading ? (
        <LoadingSkeleton lines={3} cards={2} />
      ) : evidenceQuery.isError ? (
        <div role="alert" className="space-y-3 rounded-md border border-line bg-surface p-4">
          <p className="text-sm text-status-rejected-no-path-fg">{t('evidence.error')}</p>
          <button
            type="button"
            onClick={() => {
              void evidenceQuery.refetch();
            }}
            className="inline-flex min-h-11 items-center rounded-md border border-line-strong px-4 py-2 text-sm font-semibold text-ink"
          >
            {t('common.retry')}
          </button>
        </div>
      ) : chartItems.length === 0 ? (
        <p className="rounded-md border border-line bg-surface p-4 text-sm text-ink-muted">
          {t('evidence.empty')}
        </p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {chartItems.map(({ chart, rows }) => (
            <div key={chart.id} className="space-y-3">
              <DataChart
                title={t(chart.title_key)}
                summary={t(chart.summary_key, { n: chart.sample_size, ...chart.params })}
                caption={t('evidence.tableCaption', { title: t(chart.title_key) })}
                valueColumnLabel={t(chart.unit_key)}
                detailColumnLabel={t('evidence.sampleSizeHeader')}
                rows={rows}
              />
              <Accordion title={t('evidence.howMeasured')}>
                <p>{t(chart.methodology_key)}</p>
              </Accordion>
            </div>
          ))}
        </div>
      )}
    </article>
  );
}
