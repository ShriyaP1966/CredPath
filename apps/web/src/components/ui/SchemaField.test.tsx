import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import i18next from 'i18next';
import { I18nextProvider, initReactI18next } from 'react-i18next';
import type { ReactElement } from 'react';
import en from '../../locales/en.json';
import type { SchemaFeature } from '../../api/types';
import { SchemaField, isInputFeature, optionKey } from './SchemaField';

afterEach(cleanup);

function withI18n(ui: ReactElement, extra: Record<string, string> = {}): ReactElement {
  const instance = i18next.createInstance();
  void instance.use(initReactI18next).init({
    lng: 'en',
    resources: { en: { translation: { ...en, ...extra } } },
    interpolation: { escapeValue: false },
    initAsync: false,
  });
  return <I18nextProvider i18n={instance}>{ui}</I18nextProvider>;
}

const numeric: SchemaFeature = {
  name: 'balance',
  label_key: 'feature.balance.label',
  type: 'numeric',
  role: 'feature',
  mutability: 'mutable',
  bounds: { min: 0, max: 1000 },
  step: 10,
};
const categorical: SchemaFeature = {
  name: 'employment',
  label_key: 'feature.employment.label',
  type: 'categorical',
  role: 'feature',
  mutability: 'mutable',
  categories: ['part_time', 'full_time'],
};
const binary: SchemaFeature = {
  name: 'has_guarantor',
  label_key: 'feature.has_guarantor.label',
  type: 'binary',
  role: 'feature',
  mutability: 'mutable',
};

describe('SchemaField', () => {
  it('renders an accessible numeric input whose bounds and step come from the schema', () => {
    render(withI18n(<SchemaField feature={numeric} value={5} onChange={vi.fn()} />));
    const input = screen.getByLabelText('Outstanding balance') as HTMLInputElement;
    expect(input.type).toBe('number');
    expect(input.min).toBe('0');
    expect(input.max).toBe('1000');
    expect(input.step).toBe('10');
    expect(input.value).toBe('5');
    expect(screen.getByText('Between 0 and 1000').id).toBe(
      input.getAttribute('aria-describedby'),
    );
  });

  it('renders feature.unit_key alongside the label when provided', () => {
    const withUnit: SchemaFeature = { ...numeric, unit_key: 'unit.inr' };
    render(
      withI18n(<SchemaField feature={withUnit} value={5} onChange={vi.fn()} />, {
        'unit.inr': 'INR',
      }),
    );
    expect(screen.getByLabelText('Outstanding balance (INR)')).toBeInTheDocument();
  });

  it('swap test: changing the schema changes the field with no code edit', () => {
    const tighter = { ...numeric, bounds: { min: 1, max: 9 }, step: 1 };
    render(withI18n(<SchemaField feature={tighter} value={undefined} onChange={vi.fn()} />));
    const input = screen.getByLabelText('Outstanding balance') as HTMLInputElement;
    expect([input.min, input.max, input.step]).toEqual(['1', '9', '1']);
    expect(screen.getByText('Between 1 and 9')).toBeTruthy();
  });

  it('reports numeric changes as numbers', () => {
    const onChange = vi.fn();
    render(withI18n(<SchemaField feature={numeric} value={undefined} onChange={onChange} />));
    fireEvent.change(screen.getByLabelText('Outstanding balance'), { target: { value: '42' } });
    expect(onChange).toHaveBeenLastCalledWith('balance', 42);
  });

  it('reports a cleared numeric input as an empty string', () => {
    const onChange = vi.fn();
    render(withI18n(<SchemaField feature={numeric} value={42} onChange={onChange} />));
    fireEvent.change(screen.getByLabelText('Outstanding balance'), { target: { value: '' } });
    expect(onChange).toHaveBeenLastCalledWith('balance', '');
  });

  it('builds select options from the schema categories with translated labels', () => {
    const onChange = vi.fn();
    render(withI18n(<SchemaField feature={categorical} value={undefined} onChange={onChange} />));
    const select = screen.getByLabelText('Employment') as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.text)).toEqual([
      'Choose an option',
      'Part-time',
      'Full-time',
    ]);
    fireEvent.change(select, { target: { value: 'full_time' } });
    expect(onChange).toHaveBeenLastCalledWith('employment', 'full_time');
  });

  it('renders a checkbox for binary features', () => {
    const onChange = vi.fn();
    render(withI18n(<SchemaField feature={binary} value={false} onChange={onChange} />));
    const box = screen.getByLabelText('Has a guarantor') as HTMLInputElement;
    expect(box.type).toBe('checkbox');
    fireEvent.click(box);
    expect(onChange).toHaveBeenLastCalledWith('has_guarantor', true);
  });

  it('shows a keyed API error as an alert linked to the input', () => {
    render(
      withI18n(
        <SchemaField
          feature={numeric}
          value={5000}
          onChange={vi.fn()}
          error={{ key: 'error.invalid_input', params: { reason: 'less_than_equal' } }}
        />,
      ),
    );
    const input = screen.getByLabelText('Outstanding balance');
    const alert = screen.getByRole('alert');
    expect(alert.textContent).toBe('Check this value (less_than_equal)');
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(input.getAttribute('aria-describedby')).toContain(alert.id);
  });

  it('has no error markup when there is no error', () => {
    render(withI18n(<SchemaField feature={binary} value={false} onChange={vi.fn()} />));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByLabelText('Has a guarantor').getAttribute('aria-invalid')).toBe('false');
  });
});

describe('helpers', () => {
  it('derives option keys from the label key', () => {
    expect(optionKey(categorical, 'part_time')).toBe('feature.employment.option.part_time');
  });

  it('only asks the applicant for non-derived model inputs', () => {
    expect(isInputFeature(numeric)).toBe(true);
    expect(isInputFeature({ ...numeric, role: 'protected' })).toBe(false);
    expect(
      isInputFeature({ ...numeric, derived: { formula: 'a / b', inputs: ['a', 'b'] } }),
    ).toBe(false);
  });
});
