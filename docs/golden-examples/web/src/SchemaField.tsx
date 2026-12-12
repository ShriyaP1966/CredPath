import { useId } from 'react';
import type { ChangeEvent, ReactElement } from 'react';
import { useTranslation } from 'react-i18next';
import type { FieldValue, MessageKey, SchemaFeature } from './schema-types';

export interface SchemaFieldProps {
  feature: SchemaFeature;
  value: FieldValue | undefined;
  onChange: (name: string, value: FieldValue) => void;
  /** A keyed error from the API (`{key, params}`); the text comes from the locale files. */
  error?: MessageKey;
}

/** Locale key of one option, by convention `<label_key minus ".label">.option.<category>`. */
export function optionKey(feature: SchemaFeature, category: string | number): string {
  return `${feature.label_key.replace(/\.label$/, '')}.option.${String(category)}`;
}

/** True for features the applicant fills in (model inputs that are not derived). */
export function isInputFeature(feature: SchemaFeature): boolean {
  return feature.role === 'feature' && feature.derived === undefined;
}

/**
 * One form field built entirely from a schema feature: no feature name, bound, label or option
 * text is written in this file. Labels and messages are locale keys; bounds, step and categories
 * come from the schema. Accessible by construction: real <label>, helper text and error linked
 * with aria-describedby, aria-invalid, and the error announced with role="alert".
 */
export function SchemaField({ feature, value, onChange, error }: SchemaFieldProps): ReactElement {
  const { t } = useTranslation();
  const id = useId();
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;

  const describedBy = [feature.bounds ? helpId : null, error ? errorId : null]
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
        min={feature.bounds?.min}
        max={feature.bounds?.max}
        step={feature.step}
        value={typeof value === 'number' ? value : ''}
        onChange={(e: ChangeEvent<HTMLInputElement>) =>
          onChange(feature.name, Number.isNaN(e.target.valueAsNumber) ? '' : e.target.valueAsNumber)
        }
      />
    );
  } else if (feature.type === 'binary') {
    control = (
      <input
        {...common}
        type="checkbox"
        checked={value === true}
        onChange={(e: ChangeEvent<HTMLInputElement>) => onChange(feature.name, e.target.checked)}
      />
    );
  } else {
    control = (
      <select
        {...common}
        value={value === undefined ? '' : String(value)}
        onChange={(e: ChangeEvent<HTMLSelectElement>) => onChange(feature.name, e.target.value)}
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
    <div className="field">
      <label htmlFor={id}>{t(feature.label_key)}</label>
      {control}
      {feature.bounds ? (
        <p id={helpId} className="field-help">
          {t('form.field.range_hint', { min: feature.bounds.min, max: feature.bounds.max })}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} role="alert" className="field-error">
          {t(error.key, error.params ?? {})}
        </p>
      ) : null}
    </div>
  );
}
