import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import i18n from '../i18n';
import evidence from '../data/evidence.json';
import type { EvidenceData } from '../data/evidence';
import { renderApp } from '../test/render';
import EvidencePage from './EvidencePage';

const data: EvidenceData = evidence;
const REPORT_PATH = resolve(__dirname, '../../../../reports/report.md');
const FORBIDDEN = /guarantee|complian|certified|bank-grade|RBI-approved/i;

afterEach(async () => {
  await i18n.changeLanguage('en');
  vi.restoreAllMocks();
});

function localeText(locale: Record<string, unknown>, key: string): string | undefined {
  const value = key.split('.').reduce<unknown>((node, part) => {
    return typeof node === 'object' && node !== null
      ? (node as Record<string, unknown>)[part]
      : undefined;
  }, locale);
  return typeof value === 'string' ? value : undefined;
}

describe('evidence page', () => {
  it('renders the recorded evaluation numbers and makes no network request', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch');
    const xhrSpy = vi.spyOn(XMLHttpRequest.prototype, 'open');

    // The page alone, without the shell (whose footer makes its own /version request).
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <EvidencePage />
      </QueryClientProvider>,
    );

    expect(await screen.findByRole('heading', { level: 1, name: /Benchmark results/ })).toBeVisible();

    // Provenance: dataset, bundle version, seed and test rows come from the data file.
    expect(
      await screen.findByText(/Evaluated on the taiwan_default v1 bundle.*seed 20261212, 6000 test rows/),
    ).toBeInTheDocument();

    // Numbers are shown exactly as in the report, with their intervals and sample sizes.
    const validity = await screen.findByRole('table', { name: /Validity after a model update/ });
    expect(within(validity).getByText('0.8773 [0.8114, 0.9376]')).toBeInTheDocument();
    expect(within(validity).getByText('0.7727 [0.6647, 0.8659]')).toBeInTheDocument();
    expect(within(validity).getAllByText('n = 40')).toHaveLength(2);

    const gate = screen.getByRole('table', { name: /Reliability gate/ });
    expect(within(gate).getAllByText('0.1667 [0.1081, 0.2481]')).toHaveLength(2);
    expect(within(gate).getAllByText('n = 120')).toHaveLength(2);

    const impact = screen.getByRole('table', { name: /approval-rate ratio/ });
    expect(within(impact).getByRole('rowheader', { name: 'Education' })).toBeInTheDocument();
    expect(within(impact).getByText('0.7841')).toBeInTheDocument();
    expect(within(impact).getAllByText('Not reported').length).toBeGreaterThan(0);

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(xhrSpy).not.toHaveBeenCalled();
  });

  it('says CredPath is higher but not proven, and that the reliability gate made no difference', async () => {
    renderApp(['/evidence']);

    expect(await screen.findByText(/is higher than the naive baseline's/)).toHaveTextContent(
      /intervals overlap, so this is not proven/,
    );
    expect(screen.getByText(/the reliability gate made no difference/)).toBeInTheDocument();
  });

  it('presents the EDUCATION disparate impact as an audit finding and never calls the model fair', async () => {
    renderApp(['/evidence']);

    const finding = await screen.findByText(/Audit finding: EDUCATION has the lowest ratio/);
    expect(finding).toHaveTextContent(/needs investigation/);
    expect(finding).toHaveTextContent(/nothing here says the model is fair/);
  });

  it('does not show a plausibility number or any forbidden claim word', async () => {
    const { container } = renderApp(['/evidence']);
    await screen.findByRole('heading', { level: 1, name: /Benchmark results/ });
    await screen.findByRole('table', { name: /Validity after a model update/ });

    const text = container.textContent ?? '';
    expect(text).not.toMatch(/plausib/i);
    expect(text).not.toMatch(FORBIDDEN);
  });

  it('has an English and a Hindi text for every key the data refers to, and none use forbidden words', async () => {
    const en = (await import('../locales/en.json')).default as Record<string, unknown>;
    const hi = (await import('../locales/hi.json')).default as Record<string, unknown>;

    const keys = data.charts.flatMap((chart) => [
      chart.title_key,
      chart.summary_key,
      chart.methodology_key,
      chart.unit_key,
      ...chart.points.map((point) => point.label_key),
    ]);
    for (const key of keys) {
      expect(localeText(en, key), `en ${key}`).toBeTruthy();
      expect(localeText(hi, key), `hi ${key}`).toBeTruthy();
      expect(localeText(en, key)).not.toMatch(FORBIDDEN);
    }
  });

  it('renders in Hindi without leaking raw keys', async () => {
    await i18n.changeLanguage('hi');
    const { container } = renderApp(['/evidence']);

    await screen.findByRole('heading', { level: 1, name: /बेंचमार्क परिणाम/ });
    await screen.findByText(/0\.8773 \[0\.8114, 0\.9376\]/, { selector: 'td' });
    expect(container.textContent).not.toMatch(/evidence\.(charts|labels|units)\./);
  });
});

describe.skipIf(!existsSync(REPORT_PATH))('evidence data against reports/report.md', () => {
  const report = existsSync(REPORT_PATH) ? readFileSync(REPORT_PATH, 'utf8') : '';
  // Every number token in the report, as written (so 0.1 matches "0.1", never a rounded form).
  const reported = new Set(report.match(/\d+(?:\.\d+)?/g) ?? []);

  it('every number in the data file appears in the report exactly as written', () => {
    const numbers: number[] = [
      data.source.seed,
      data.source.test_rows,
      ...data.charts.flatMap((chart) => [
        ...(chart.sample_size === undefined ? [] : [chart.sample_size]),
        ...Object.values(chart.params ?? {}).filter((v): v is number => typeof v === 'number'),
        ...chart.points.flatMap((p) => [p.value, p.ci_low, p.ci_high]),
      ]),
    ].filter((n): n is number => n !== undefined);

    const missing = numbers.filter((n) => !reported.has(String(n)));
    expect(missing).toEqual([]);
  });

  it('copied string parameters and hashes match the report', () => {
    expect(report).toContain(data.source.bundle_hash);
    expect(report).toContain(data.source.config_hash);
    for (const chart of data.charts) {
      for (const value of Object.values(chart.params ?? {})) {
        if (typeof value === 'string') {
          expect(report).toContain(value);
        }
      }
    }
  });

  it('contains no plausibility figure', () => {
    expect(JSON.stringify(data)).not.toMatch(/plausib/i);
  });
});
