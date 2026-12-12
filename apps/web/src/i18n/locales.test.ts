import { describe, expect, it } from 'vitest';
import en from '../locales/en.json';
import hi from '../locales/hi.json';
import { CREDPATH_STATUSES } from '../domain/status';

type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };

/** Mirror of scripts/check_locales.py so `npm test` catches drift too. */
function flattenKeys(value: JsonValue, prefix = ''): string[] {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    return prefix ? [prefix] : [];
  }

  return Object.entries(value).flatMap(([key, child]) => {
    if (key.startsWith('_')) {
      return [];
    }
    const path = prefix ? `${prefix}.${key}` : key;
    return flattenKeys(child as JsonValue, path);
  });
}

describe('locale files', () => {
  const englishKeys = flattenKeys(en as JsonValue).sort();
  const hindiKeys = flattenKeys(hi as JsonValue).sort();

  it('have identical key sets', () => {
    expect(hindiKeys).toEqual(englishKeys);
  });

  it('carry a label and description for every status', () => {
    for (const status of CREDPATH_STATUSES) {
      expect(englishKeys).toContain(`status.${status}.label`);
      expect(englishKeys).toContain(`status.${status}.description`);
    }
  });

  it('marks Hindi as a draft until a fluent reviewer signs off', () => {
    expect(hi._meta.status).toBe('draft');
  });
});
