import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * T1+ will add MSW for dev/test only. This guard is part of `npm run build`,
 * so a mock that leaks into the production bundle fails the build.
 */
const here = dirname(fileURLToPath(import.meta.url));
const dist = resolve(here, '..', 'dist');
const MOCK_MARKERS = [/\bmsw\b/i, /mockServiceWorker/i];
const SCANNED_EXTENSIONS = ['.js', '.mjs', '.html', '.css'];

if (!existsSync(dist)) {
  console.error(`Bundle check failed: ${dist} does not exist. Run vite build first.`);
  process.exit(1);
}

const offenders = [];

const walk = (directory) => {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = resolve(directory, entry.name);
    if (entry.isDirectory()) {
      walk(path);
      continue;
    }
    if (!SCANNED_EXTENSIONS.some((extension) => entry.name.endsWith(extension))) {
      continue;
    }
    const content = readFileSync(path, 'utf8');
    if (MOCK_MARKERS.some((marker) => marker.test(content))) {
      offenders.push(path);
    }
  }
};

walk(dist);

if (offenders.length > 0) {
  console.error('Bundle check failed: dev/test mocks found in the production build:');
  for (const path of offenders) {
    console.error(`  - ${path}`);
  }
  process.exit(1);
}

console.log('Bundle check OK: no MSW/dev-mock markers in dist.');
