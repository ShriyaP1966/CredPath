import { describe, expect, it } from 'vitest';
import { screen } from '@testing-library/react';
import { loadRecordedDemo, parseRecordedDemoPayload } from './recordedDemo';
import { RecordedOutputBadge } from '../components/ui/RecordedOutputBadge';
import { renderWithProviders } from '../test/render';

describe('recordedDemo loader', () => {
  it('loads and merges all 3 recorded cases with recourse attached', async () => {
    const bundle = await loadRecordedDemo();
    expect(bundle).not.toBeNull();
    expect(bundle?.metadata.model_version).toBeTruthy();
    expect(bundle?.metadata.bundle_hash).toBeTruthy();
    expect(bundle?.metadata.config_hash).toBeTruthy();
    expect(bundle?.metadata.recorded_at).toBeTruthy();
    expect(bundle?.cases).toHaveLength(3);

    const statuses = bundle?.cases.map((c) => c.decision.recourse_status);
    expect(statuses).toEqual(['feasible', 'low_warranty', 'no_feasible_path']);
    expect(bundle?.cases[0]?.decision.recourse_paths.length).toBeGreaterThan(0);
    expect(bundle?.cases[1]?.decision.recourse_paths.length).toBeGreaterThan(0);
    expect(bundle?.cases[2]?.decision.recourse_paths).toHaveLength(0);
  });

  it('rejects malformed or empty payloads gracefully', () => {
    expect(parseRecordedDemoPayload(null)).toBeNull();
    expect(parseRecordedDemoPayload({ cases: [] })).toBeNull();
    expect(
      parseRecordedDemoPayload({
        model_version: 'v0.1.0',
        bundle_hash: 'abcdef1234567890',
        config_hash: 'fedcba0987654321',
        recorded_at: '2026-12-13T00:00:00Z',
        cases: [],
      }),
    ).toBeNull();
  });

  it('renders RecordedOutputBadge with all 4 provenance fields', () => {
    renderWithProviders(
      <RecordedOutputBadge
        metadata={{
          model_version: 'v0.1.0',
          bundle_hash: '1234567890abcdef9999',
          config_hash: 'fedcba09876543210000',
          recorded_at: '2026-12-13T05:00:00Z',
        }}
      />,
    );

    expect(screen.getByText('Recorded real output')).toBeInTheDocument();
    expect(screen.getByText(/v0\.1\.0/)).toBeInTheDocument();
    expect(screen.getByText(/1234567890ab/)).toBeInTheDocument();
    expect(screen.getByText(/fedcba098765/)).toBeInTheDocument();
  });
});
