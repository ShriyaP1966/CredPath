import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

interface ContrastPair {
  readonly foreground: string;
  readonly background: string;
  readonly minimum: number;
  readonly label: string;
}

/**
 * WCAG 2.2 AA: 4.5:1 for normal text (1.4.3), 3:1 for non-text UI (1.4.11).
 * Values come from tokens.css, never from a component.
 */
const TEXT_MINIMUM = 4.5;
const UI_MINIMUM = 3;

const PAIRS: readonly ContrastPair[] = [
  { label: 'ink on canvas', foreground: 'ink', background: 'canvas', minimum: TEXT_MINIMUM },
  { label: 'ink on surface', foreground: 'ink', background: 'surface', minimum: TEXT_MINIMUM },
  {
    label: 'muted ink on canvas',
    foreground: 'ink-muted',
    background: 'canvas',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'subtle ink on canvas',
    foreground: 'ink-subtle',
    background: 'canvas',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'brand link on canvas',
    foreground: 'brand',
    background: 'canvas',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'brand link on surface',
    foreground: 'brand',
    background: 'surface',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'button text on brand',
    foreground: 'on-brand',
    background: 'brand',
    minimum: TEXT_MINIMUM,
  },
  { label: 'focus ring on canvas', foreground: 'focus', background: 'canvas', minimum: UI_MINIMUM },
  {
    label: 'focus ring on surface',
    foreground: 'focus',
    background: 'surface',
    minimum: UI_MINIMUM,
  },
  {
    label: 'strong border on canvas',
    foreground: 'line-strong',
    background: 'canvas',
    minimum: UI_MINIMUM,
  },
  {
    label: 'chart positive bar on surface',
    foreground: 'chart-positive',
    background: 'surface',
    minimum: UI_MINIMUM,
  },
  {
    label: 'chart negative bar on surface',
    foreground: 'chart-negative',
    background: 'surface',
    minimum: UI_MINIMUM,
  },
  {
    label: 'chart neutral bar on surface',
    foreground: 'chart-neutral',
    background: 'surface',
    minimum: UI_MINIMUM,
  },
  {
    label: 'approved text',
    foreground: 'status-approved-fg',
    background: 'status-approved-bg',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'approved border',
    foreground: 'status-approved-border',
    background: 'canvas',
    minimum: UI_MINIMUM,
  },
  {
    label: 'approved verified text',
    foreground: 'status-approved-verified-fg',
    background: 'status-approved-verified-bg',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'approved verified border',
    foreground: 'status-approved-verified-border',
    background: 'canvas',
    minimum: UI_MINIMUM,
  },
  {
    label: 'review text',
    foreground: 'status-review-fg',
    background: 'status-review-bg',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'review border',
    foreground: 'status-review-border',
    background: 'canvas',
    minimum: UI_MINIMUM,
  },
  {
    label: 'rejected with path text',
    foreground: 'status-rejected-with-path-fg',
    background: 'status-rejected-with-path-bg',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'rejected with path border',
    foreground: 'status-rejected-with-path-border',
    background: 'canvas',
    minimum: UI_MINIMUM,
  },
  {
    label: 'rejected no path text',
    foreground: 'status-rejected-no-path-fg',
    background: 'status-rejected-no-path-bg',
    minimum: TEXT_MINIMUM,
  },
  {
    label: 'rejected no path border',
    foreground: 'status-rejected-no-path-border',
    background: 'canvas',
    minimum: UI_MINIMUM,
  },
];

function extractBlock(css: string, selectorPattern: RegExp): string {
  const match = selectorPattern.exec(css);
  if (!match) {
    return '';
  }
  const startIndex = match.index + match[0].length;
  let depth = 1;
  let cursor = startIndex;
  while (cursor < css.length && depth > 0) {
    if (css[cursor] === '{') {
      depth += 1;
    } else if (css[cursor] === '}') {
      depth -= 1;
    }
    cursor += 1;
  }
  return css.slice(startIndex, cursor - 1);
}

function parseTokens(block: string): Map<string, string> {
  const tokens = new Map<string, string>();
  const declaration = /--cp-(color|status)-([a-z-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;/g;

  for (const match of block.matchAll(declaration)) {
    const [, kind, name, value] = match;
    if (kind && name && value) {
      tokens.set(kind === 'status' ? `status-${name}` : name, value);
    }
  }

  return tokens;
}

function readThemeTokens(theme: 'light' | 'dark'): Map<string, string> {
  const css = readFileSync(resolve(process.cwd(), 'src/styles/tokens.css'), 'utf8');
  const block =
    theme === 'light'
      ? extractBlock(css, /:root\s*\{/)
      : extractBlock(css, /:root\[data-theme=['"]dark['"]\][^{]*\{/);
  return parseTokens(block);
}

function relativeLuminance(hex: string): number {
  const value = hex.replace('#', '');
  const channels = [0, 2, 4].map((offset) => parseInt(value.slice(offset, offset + 2), 16) / 255);
  const [red, green, blue] = channels.map((channel) =>
    channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
  ) as [number, number, number];

  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrastRatio(first: string, second: string): number {
  const [lighter, darker] = [relativeLuminance(first), relativeLuminance(second)].sort(
    (a, b) => b - a,
  ) as [number, number];
  return (lighter + 0.05) / (darker + 0.05);
}

describe.each(['light', 'dark'] as const)('design tokens (%s theme)', (theme) => {
  it('defines every token referenced by the contrast matrix', () => {
    const tokens = readThemeTokens(theme);
    const referenced = PAIRS.flatMap((pair) => [pair.foreground, pair.background]);
    const missing = referenced.filter((name) => !tokens.has(name));
    expect(missing).toEqual([]);
  });

  it.each(PAIRS)('$label meets its contrast minimum', (pair) => {
    const tokens = readThemeTokens(theme);
    const foreground = tokens.get(pair.foreground);
    const background = tokens.get(pair.background);

    expect(foreground).toBeDefined();
    expect(background).toBeDefined();
    if (!foreground || !background) {
      return;
    }

    expect(contrastRatio(foreground, background)).toBeGreaterThanOrEqual(pair.minimum);
  });
});

describe('component token discipline', () => {

  it('keeps hex colors out of TypeScript and TSX components', () => {
    const root = resolve(process.cwd(), 'src');
    const offenders: string[] = [];

    const walk = (directory: string): void => {
      for (const entry of readdirSync(directory, { withFileTypes: true })) {
        const path = resolve(directory, entry.name);
        if (entry.isDirectory()) {
          if (entry.name !== 'test') {
            walk(path);
          }
        } else if (/\.(ts|tsx)$/.test(entry.name) && !/\.test\./.test(entry.name)) {
          const content = readFileSync(path, 'utf8');
          if (/#[0-9a-fA-F]{3,8}\b/.test(content)) {
            offenders.push(path);
          }
        }
      }
    };

    walk(root);
    expect(offenders).toEqual([]);
  });
});
