import { useTranslation } from 'react-i18next';
import { ScrollableTable } from './ScrollableTable';

export interface DataChartRow {
  id: string;
  label: string;
  value: number;
  formattedValue: string;
  tone?: 'positive' | 'negative' | 'neutral';
  detail?: string;
}

export interface DataChartProps {
  title: string;
  summary: string;
  caption: string;
  valueColumnLabel: string;
  detailColumnLabel?: string;
  rows: DataChartRow[];
  maxAbsValue?: number;
}

const TONE_FILL: Record<NonNullable<DataChartRow['tone']>, string> = {
  positive: 'bg-chart-positive',
  negative: 'bg-chart-negative',
  neutral: 'bg-chart-neutral',
};

/**
 * Accessible horizontal bar chart paired with a short text summary and a
 * semantic <table> alternative (<caption>, <th scope="col|row">).
 */
export function DataChart({
  title,
  summary,
  caption,
  valueColumnLabel,
  detailColumnLabel,
  rows,
  maxAbsValue,
}: DataChartProps) {
  const { t } = useTranslation();
  const computedMax =
    maxAbsValue ?? Math.max(...rows.map((row) => Math.abs(row.value)), 0.0001);

  const visualRows = rows.map((row) => ({
    ...row,
    widthPercent: Math.min(
      100,
      Math.max(4, Math.round((Math.abs(row.value) / computedMax) * 100)),
    ),
    barClass: TONE_FILL[row.tone ?? 'neutral'],
  }));

  return (
    <section className="space-y-3 rounded-lg border border-line bg-surface p-4 shadow-card">
      <div>
        <h3 className="text-base font-semibold text-ink">{title}</h3>
        <p className="mt-1 text-sm text-ink-muted">{summary}</p>
      </div>

      {/* Visual bar representation (paired with semantic table below for AT). */}
      <div aria-hidden="true" className="space-y-2.5 pt-1">
        {visualRows.map((row) => (
          <div key={row.id} className="space-y-1">
            <div className="flex items-baseline justify-between gap-2 text-sm">
              <span className="font-medium text-ink">{row.label}</span>
              <span className="shrink-0 font-mono text-xs text-ink-muted">
                {row.formattedValue}
              </span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-pill bg-chart-track">
              <div
                className={`h-full rounded-pill transition-[width] duration-300 ease-out motion-reduce:transition-none ${row.barClass}`}
                style={{ width: `${row.widthPercent}%` }}
              />
            </div>
          </div>
        ))}
      </div>

      <ScrollableTable ariaLabel={caption}>
        <table className="w-full border-collapse text-left text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-line bg-canvas text-xs font-semibold uppercase tracking-wide text-ink-muted">
              <th scope="col" className="px-3 py-2">
                {t('chart.factorColumn')}
              </th>
              <th scope="col" className="px-3 py-2">
                {valueColumnLabel}
              </th>
              {detailColumnLabel ? (
                <th scope="col" className="px-3 py-2">
                  {detailColumnLabel}
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-b border-line last:border-b-0">
                <th scope="row" className="px-3 py-2 font-medium text-ink">
                  {row.label}
                </th>
                <td className="px-3 py-2 font-mono text-xs text-ink-muted">{row.formattedValue}</td>
                {detailColumnLabel ? (
                  <td className="px-3 py-2 text-ink-muted">{row.detail ?? ''}</td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollableTable>
    </section>
  );
}
