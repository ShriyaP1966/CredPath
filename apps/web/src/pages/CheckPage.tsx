import { useMutation, useQuery } from '@tanstack/react-query';
import { useRef, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../api/client';
import { runCheck } from '../api/runCheck';
import { LoadingSkeleton } from '../components/ui/LoadingSkeleton';
import { setLiveReport } from '../state/liveReport';
import type { FieldValue, SchemaFeature } from '../api/types';
import {
  isInputFeature,
  SchemaField,
  type FieldErrorMessage,
} from '../components/ui/SchemaField';

interface FormValidationError {
  featureName: string;
  inputId: string;
  labelKey: string;
  error: FieldErrorMessage;
}

const EXCLUDED_SUBMIT_FIELDS = new Set(['SEX', 'EDUCATION', 'MARRIAGE', 'AGE', 'ID']);

const BUILT_IN_EXAMPLE_APPLICANT: Record<string, FieldValue> = {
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
};

function sanitizeInputs(raw: Record<string, FieldValue>): Record<string, FieldValue> {
  const clean: Record<string, FieldValue> = {};
  for (const [key, val] of Object.entries(raw)) {
    if (!EXCLUDED_SUBMIT_FIELDS.has(key)) {
      clean[key] = val;
    }
  }
  return clean;
}

function validateFeature(
  feature: SchemaFeature,
  value: FieldValue | undefined,
): FieldErrorMessage | undefined {
  if (feature.type === 'binary') {
    return undefined;
  }
  if (value === undefined || value === '') {
    return { key: 'form.errors.required' };
  }
  if (feature.type === 'numeric') {
    if (typeof value !== 'number' || Number.isNaN(value)) {
      return { key: 'form.errors.numberRequired' };
    }
    if (feature.bounds) {
      if (value < feature.bounds.min || value > feature.bounds.max) {
        return {
          key: 'form.errors.outOfRange',
          params: { min: feature.bounds.min, max: feature.bounds.max },
        };
      }
    }
  }
  return undefined;
}

export default function CheckPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const errorSummaryRef = useRef<HTMLDivElement>(null);

  const [values, setValues] = useState<Record<string, FieldValue>>({});
  const [errors, setErrors] = useState<FormValidationError[]>([]);
  const [submitStatusMessage, setSubmitStatusMessage] = useState<string>('');

  const schemaQuery = useQuery({
    queryKey: ['schema'],
    queryFn: credPathApi.getSchema,
  });

  const samplesQuery = useQuery({
    queryKey: ['samples'],
    queryFn: async () => {
      try {
        return await credPathApi.getSamples();
      } catch {
        // /v1/samples may not be enabled on the backend; fall back quietly to the built-in example.
        return [];
      }
    },
    retry: false,
  });

  const submitMutation = useMutation({
    // The API keeps no decision record, so the report is built here from POST /v1/decisions and
    // (when rejected) POST /v1/recourse, then handed to the report page in memory.
    mutationFn: (inputs: Record<string, FieldValue>) => runCheck(inputs),
    onSuccess: (report) => {
      setLiveReport(report);
      navigate('/report');
    },
    onError: () => {
      setSubmitStatusMessage(t('check.submitError'));
    },
  });

  const inputFeatures = (schemaQuery.data?.features ?? []).filter(isInputFeature);

  const handleFieldChange = (name: string, value: FieldValue) => {
    setValues((prev) => ({ ...prev, [name]: value }));
    setErrors((prev) => prev.filter((item) => item.featureName !== name));
  };

  const handleFillSample = () => {
    const sample = samplesQuery.data?.[0];
    const sourceValues = sample ? sample.values : BUILT_IN_EXAMPLE_APPLICANT;
    setValues(sanitizeInputs(sourceValues));
    setErrors([]);
    setSubmitStatusMessage(t('check.sampleLoaded'));
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitStatusMessage('');

    const nextErrors: FormValidationError[] = [];
    for (const feature of inputFeatures) {
      const err = validateFeature(feature, values[feature.name]);
      if (err) {
        nextErrors.push({
          featureName: feature.name,
          inputId: `field-${feature.name}`,
          labelKey: feature.label_key,
          error: err,
        });
      }
    }

    if (nextErrors.length > 0) {
      setErrors(nextErrors);
      queueMicrotask(() => {
        errorSummaryRef.current?.focus();
      });
      return;
    }

    setSubmitStatusMessage(t('check.submitting'));
    submitMutation.mutate(sanitizeInputs(values));
  };

  const errorByName = new Map(errors.map((item) => [item.featureName, item.error]));

  return (
    <article className="mx-auto max-w-3xl space-y-6 py-8 sm:py-12">
      <header className="space-y-2">
        <p className="text-sm font-semibold uppercase tracking-wide text-brand">
          {t('check.eyebrow')}
        </p>
        <h1 className="text-3xl font-bold tracking-[-0.025em] text-ink">{t('check.title')}</h1>
        <p className="text-base text-ink-muted">{t('check.intro')}</p>
      </header>

      <div aria-live="polite" className="sr-only">
        {submitStatusMessage}
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-md border border-line bg-surface p-4">
        <p className="flex-1 text-sm text-ink-muted">{t('check.exampleLabel')}</p>
        <button
          type="button"
          onClick={handleFillSample}
          className="inline-flex min-h-11 items-center rounded-md border border-line-strong bg-canvas px-4 py-2 text-sm font-semibold text-ink transition-colors hover:bg-surface"
        >
          {t('check.loadExample')}
        </button>
      </div>

      {schemaQuery.isLoading ? (
        <LoadingSkeleton lines={4} cards={2} />
      ) : schemaQuery.isError ? (
        <div
          role="alert"
          className="space-y-3 rounded-md border border-status-rejected-no-path-border bg-status-rejected-no-path-bg p-4 text-status-rejected-no-path-fg"
        >
          <p className="text-sm font-medium">{t('check.schemaError')}</p>
          <button
            type="button"
            onClick={() => {
              void schemaQuery.refetch();
            }}
            className="inline-flex min-h-11 items-center rounded-md border border-status-rejected-no-path-border bg-surface px-4 py-2 text-sm font-semibold text-ink"
          >
            {t('common.retry')}
          </button>
        </div>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          {errors.length > 0 ? (
            <div
              ref={errorSummaryRef}
              tabIndex={-1}
              role="alert"
              aria-labelledby="error-summary-heading"
              className="rounded-md border border-status-rejected-no-path-border bg-status-rejected-no-path-bg p-4 text-status-rejected-no-path-fg"
            >
              <h2 id="error-summary-heading" className="text-base font-semibold">
                {t('form.errorSummary.title', { count: errors.length })}
              </h2>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                {errors.map((item) => (
                  <li key={item.featureName}>
                    <a
                      href={`#${item.inputId}`}
                      onClick={(e) => {
                        e.preventDefault();
                        document.getElementById(item.inputId)?.focus();
                      }}
                      className="underline"
                    >
                      {t(item.labelKey)}: {t(item.error.key, item.error.params ?? {})}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="space-y-4">
            {inputFeatures.map((feature) => (
              <SchemaField
                key={feature.name}
                inputId={`field-${feature.name}`}
                feature={feature}
                value={values[feature.name]}
                onChange={handleFieldChange}
                error={errorByName.get(feature.name)}
              />
            ))}
          </div>

          {submitMutation.isError ? (
            <p
              role="alert"
              className="rounded-md border border-status-rejected-no-path-border bg-status-rejected-no-path-bg p-3 text-sm font-medium text-status-rejected-no-path-fg"
            >
              {t('check.submitError')}
            </p>
          ) : null}

          <div className="pt-2">
            <button
              type="submit"
              disabled={submitMutation.isPending}
              className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-brand px-6 py-3 text-base font-semibold text-on-brand transition-colors hover:bg-brand-strong disabled:opacity-60 sm:w-auto"
            >
              {submitMutation.isPending ? t('check.submitting') : t('check.submit')}
            </button>
          </div>
        </form>
      )}
    </article>
  );
}
