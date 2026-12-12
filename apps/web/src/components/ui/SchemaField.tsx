import { useId } from 'react';
import type { ChangeEvent, ReactElement } from 'react';
import { useTranslation } from 'react-i18next';
import type { FieldValue, SchemaFeature } from '../../api/types';

export interface FieldErrorMessage {
  key: string;
  params?: Record<string, string | number>;
}

export interface SchemaFieldProps {
  feature: SchemaFeature;
  value: FieldValue | undefined;
  onChange: (name: string, value: FieldValue) => void;
  error?: FieldErrorMessage;
  inputId?: string;
}

export function optionKey(feature: SchemaFeature, category: string | number): string {
  return `${feature.label_key.replace(/\.label$/, '')}.option.${String(category)}`;
}

export function isInputFeature(feature: SchemaFeature): boolean {
  return feature.role === 'feature' && feature.derived === undefined;
}

const INPUT_BASE =
  'mt-1.5 block min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-base text-ink transition-colors';

/**
 * Schema-driven form field: no feature name, bound, label or option text is
 * hardcoded. Programmatic <label>, aria-describedby helper + error, and 44px+ target.
 */
export function SchemaField({
  feature,
  value,
  onChange,
  error,
  inputId,
}: SchemaFieldProps): ReactElement {
  const { t } = useTranslation();
  const generatedId = useId();
  const id = inputId ?? generatedId;
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;

  const hasHelp = Boolean(feature.bounds || feature.help_key);
  const describedBy = [hasHelp ? helpId : null, error ? errorId : null]
    .filter((part): part is string => part !== null)
    .join(' ');

  const common = {
    id,
    name: feature.name,
    'aria-invalid': error !== undefined,
    'aria-describedby': describedBy === '' ? undefined : describedBy,
  };

  let control: ReactElement;
  if (feature.type === 'numeric') {
    control = (
      <input
        {...common}
        type="number"
        inputMode="decimal"
        min={feature.bounds?.min}
        max={feature.bounds?.max}
        step={feature.step}
        value={typeof value === 'number' ? value : ''}
        onChange={(e: ChangeEvent<HTMLInputElement>) =>
          onChange(feature.name, Number.isNaN(e.target.valueAsNumber) ? '' : e.target.valueAsNumber)
        }
        className={INPUT_BASE}
      />
    );
  } else if (feature.type === 'binary') {
    control = (
      <div className="mt-1.5 flex min-h-11 items-center gap-3">
        <input
          {...common}
          type="checkbox"
          checked={value === true}
          onChange={(e: ChangeEvent<HTMLInputElement>) => onChange(feature.name, e.target.checked)}
          className="h-5 w-5 shrink-0 rounded border-line-strong text-brand"
        />
        <span className="text-sm text-ink-muted">{t('form.field.binaryHint')}</span>
      </div>
    );
  } else {
    control = (
      <select
        {...common}
        value={value === undefined ? '' : String(value)}
        onChange={(e: ChangeEvent<HTMLSelectElement>) => onChange(feature.name, e.target.value)}
        className={INPUT_BASE}
      >
        <option value="">{t('form.field.choose')}</option>
        {(feature.categories ?? []).map((category) => (
          <option key={String(category)} value={String(category)}>
            {t(optionKey(feature, category))}
          </option>
        ))}
      </select>
    );
  }

  return (
    <div className="rounded-md border border-line bg-surface p-4">
      <label htmlFor={id} className="block text-sm font-semibold text-ink">
        {t(feature.label_key)}
        {feature.unit_key ? (
          <>
            {' '}
            <span className="font-normal text-ink-muted">({t(feature.unit_key)})</span>
          </>
        ) : null}
      </label>
      {control}
      {hasHelp ? (
        <p id={helpId} className="mt-1.5 text-xs text-ink-muted">
          {feature.help_key ? `${t(feature.help_key)} ` : ''}
          {feature.bounds
            ? t('form.field.range_hint', { min: feature.bounds.min, max: feature.bounds.max })
            : ''}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} role="alert" className="mt-1.5 text-sm font-medium text-status-rejected-no-path-fg">
          {t(error.key, error.params ?? {})}
        </p>
      ) : null}
    </div>
  );
}
