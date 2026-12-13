import { useMutation } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { runCheck } from '../api/runCheck';
import type { SampleApplicant } from '../api/types';
import { setLiveReport } from '../state/liveReport';

const BUILT_IN_DEMO_APPLICANTS: SampleApplicant[] = [
  {
    id: 'demo-example-1',
    label_key: 'demo.samples.exampleOne.label',
    summary_key: 'demo.samples.exampleOne.summary',
    values: {
      LIMIT_BAL: 50000,
      PAY_0: 2,
      PAY_2: 0,
      PAY_3: 0,
      PAY_4: 0,
      PAY_5: 0,
      PAY_6: 0,
      BILL_AMT1: 45000,
      BILL_AMT2: 42000,
      BILL_AMT3: 39000,
      BILL_AMT4: 35000,
      BILL_AMT5: 30000,
      BILL_AMT6: 25000,
      PAY_AMT1: 1500,
      PAY_AMT2: 2000,
      PAY_AMT3: 2000,
      PAY_AMT4: 2000,
      PAY_AMT5: 2000,
      PAY_AMT6: 2000,
    },
  },
  {
    id: 'demo-example-2',
    label_key: 'demo.samples.exampleTwo.label',
    summary_key: 'demo.samples.exampleTwo.summary',
    values: {
      LIMIT_BAL: 200000,
      PAY_0: 0,
      PAY_2: 0,
      PAY_3: 0,
      PAY_4: 0,
      PAY_5: 0,
      PAY_6: 0,
      BILL_AMT1: 30000,
      BILL_AMT2: 28000,
      BILL_AMT3: 26000,
      BILL_AMT4: 24000,
      BILL_AMT5: 22000,
      BILL_AMT6: 20000,
      PAY_AMT1: 10000,
      PAY_AMT2: 10000,
      PAY_AMT3: 10000,
      PAY_AMT4: 10000,
      PAY_AMT5: 10000,
      PAY_AMT6: 10000,
    },
  },
];

export default function DemoPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  // Same path as the Apply form: decision, then recourse if rejected, then the in-memory report.
  const openMutation = useMutation({
    mutationFn: (sample: SampleApplicant) => runCheck(sample.values),
    onSuccess: (report) => {
      setLiveReport(report);
      navigate('/report');
    },
  });

  const openSample = (index: number) => {
    const sample = BUILT_IN_DEMO_APPLICANTS[index];
    if (sample) {
      openMutation.mutate(sample);
    }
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
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="demo-samples-heading" className="text-lg font-semibold text-ink">
              {t('demo.samples.title')}
            </h2>
            <span className="inline-flex items-center rounded-pill border border-line-strong bg-canvas px-2.5 py-0.5 text-xs font-semibold text-ink-muted">
              {t('demo.samples.modeBadge')}
            </span>
          </div>
          <p className="text-sm text-ink-muted">{t('demo.samples.subtitle')}</p>
        </div>

        {openMutation.isError ? (
          <p
            role="alert"
            className="mt-4 rounded-md border border-status-rejected-no-path-border bg-status-rejected-no-path-bg p-3 text-sm font-medium text-status-rejected-no-path-fg"
          >
            {t('demo.samples.openError')}
          </p>
        ) : null}

        <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {BUILT_IN_DEMO_APPLICANTS.map((sample, index) => (
            <li key={sample.id}>
              <button
                type="button"
                disabled={openMutation.isPending}
                onClick={() => {
                  openSample(index);
                }}
                className="flex min-h-11 w-full flex-col items-start gap-2 rounded-control border border-line bg-canvas p-4 text-left transition-colors hover:border-brand hover:bg-mint-soft"
              >
                <span className="font-display text-base font-semibold text-ink">
                  {t(sample.label_key)}
                </span>
                <span className="text-sm text-ink-muted">{t(sample.summary_key)}</span>
                <span className="text-sm font-semibold text-brand">
                  {openMutation.isPending && openMutation.variables?.id === sample.id
                    ? t('demo.samples.opening')
                    : t('demo.samples.open')}
                </span>
              </button>
            </li>
          ))}
        </ul>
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
