import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { credPathApi } from '../api/client';
import type { DecisionReport, SampleApplicant, SchemaResponse } from '../api/types';
import { renderApp } from '../test/render';

function makeReport(withCi: boolean): DecisionReport {
  return {
    id: 'dec-warranty-1',
    created_at: '2026-12-12T10:00:00Z',
    status: 'rejected_with_path',
    score: 0.42,
    threshold: 0.5,
    summary_key: 'status.rejected_with_path.description',
    review_requested: false,
    inputs: { balance: 12000 },
    reasons: [],
    recourse_paths: [
      {
        id: 'path-a',
        title_key: 'report.paths.pathLabel',
        steps: [
          {
            feature: 'balance',
            label_key: 'report.reasons.impactColumn',
            from_value: 12000,
            to_value: 8000,
            action_key: 'path.step.decrease',
            action_params: { feature: 'balance', from: 12000, to: 8000, months: 3 },
          },
        ],
        estimated_months: 3,
        effort_level: 'low',
        warranty_level: 'high',
        warranty_score: 0.82,
        ...(withCi ? { warranty_ci: [0.74, 0.89] as [number, number] } : {}),
        verification_status: 'verified',
      },
    ],
  };
}

const SAMPLE_LIST: SampleApplicant[] = [
  {
    id: 'sample-1',
    label_key: 'home.preview.title',
    summary_key: 'status.rejected_with_path.description',
    decision_id: 'dec-warranty-1',
    values: { balance: 12000 },
  },
];

const EMPTY_SCHEMA: SchemaResponse = {
  dataset_id: 'test',
  version: '1.0.0',
  features: [],
};

describe('Recourse Warranty CI rendering on HomePage and ReportPage', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('HomePage renders warranty with 95% CI when warranty_ci is present', async () => {
    vi.spyOn(credPathApi, 'getSamples').mockResolvedValue(SAMPLE_LIST);
    vi.spyOn(credPathApi, 'getDecision').mockResolvedValue(makeReport(true));

    renderApp(['/']);

    const matches = await screen.findAllByText(/82% \(95% CI: 74–89%\)/);
    expect(matches.length).toBeGreaterThanOrEqual(1);
  });

  it('HomePage renders built-in Demo mode fallback from docs/demo-cases.md when API is unreachable', async () => {
    vi.spyOn(credPathApi, 'getSamples').mockRejectedValue(new Error('offline'));

    renderApp(['/']);

    expect(await screen.findByText('Demo mode')).toBeInTheDocument();
    expect(screen.getByText(/90% \(95% CI: 70–97%\)/)).toBeInTheDocument();
    expect(screen.queryByText(/Could not load the sample report/i)).not.toBeInTheDocument();
  });

  it('HomePage renders pending interval instead of a bare % when warranty_ci is missing', async () => {
    vi.spyOn(credPathApi, 'getSamples').mockResolvedValue(SAMPLE_LIST);
    vi.spyOn(credPathApi, 'getDecision').mockResolvedValue(makeReport(false));

    renderApp(['/']);

    const pendingMatches = await screen.findAllByText(/pending interval/i);
    expect(pendingMatches.length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/82%/)).not.toBeInTheDocument();
  });

  it('ReportPage renders CI and assumed-noise-model framing when warranty_ci is present', async () => {
    vi.spyOn(credPathApi, 'getDecision').mockResolvedValue(makeReport(true));
    vi.spyOn(credPathApi, 'getSchema').mockResolvedValue(EMPTY_SCHEMA);

    renderApp(['/report/dec-warranty-1']);

    expect(await screen.findByText(/Recourse warranty: 82% \(95% CI: 74–89%\)/)).toBeInTheDocument();
    expect(screen.getByText(/Strong warranty \(82%, 95% CI: 74–89%\)/)).toBeInTheDocument();
    expect(
      screen.getByText(/Estimated robustness under an assumed noise model/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Real measurement error may differ/i)).toBeInTheDocument();
  });

  it('ReportPage renders pending interval instead of a bare % when warranty_ci is missing', async () => {
    vi.spyOn(credPathApi, 'getDecision').mockResolvedValue(makeReport(false));
    vi.spyOn(credPathApi, 'getSchema').mockResolvedValue(EMPTY_SCHEMA);

    renderApp(['/report/dec-warranty-1']);

    expect(await screen.findByText(/Recourse warranty: pending interval/i)).toBeInTheDocument();
    expect(screen.getByText(/Strong warranty \(pending interval\)/i)).toBeInTheDocument();
    expect(screen.queryByText(/82%/)).not.toBeInTheDocument();
  });
});
