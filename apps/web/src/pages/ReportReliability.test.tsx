import { screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { credPathApi } from '../api/client';
import type { ApiProvenance } from '../api/types';
import { clearLiveReport, setLiveReport, type LiveReport } from '../state/liveReport';
import { MINI_SCHEMA } from '../test/liveFixtures';
import { renderApp } from '../test/render';

const PROVENANCE: ApiProvenance = {
  model_version: 'v0',
  bundle_hash: 'a'.repeat(64),
  config_hash: 'b'.repeat(64),
  created_at: '2026-12-12T10:00:00Z',
};

function report(overrides: Partial<LiveReport> = {}): LiveReport {
  return {
    inputs: { PAY_0: 1 },
    response: {
      decision: {
        decision: 'rejected',
        risk: 0.35,
        approval_threshold: 0.3,
        input_hash: 'c'.repeat(64),
        provenance: PROVENANCE,
        review_reason_keys: [],
      },
      explanation: null,
      recourse: null,
    },
    recourse: null,
    recourseFailed: false,
    ...overrides,
  };
}

describe('report page reliability notes and low-warranty notice', () => {
  beforeEach(() => {
    vi.spyOn(credPathApi, 'getSchema').mockResolvedValue(MINI_SCHEMA);
  });

  afterEach(() => {
    clearLiveReport();
    vi.restoreAllMocks();
  });

  it('shows the review reason from the API as a note when the decision is held for review', async () => {
    const base = report();
    setLiveReport(
      report({
        response: {
          ...base.response,
          decision: {
            ...base.response.decision,
            review_reason_keys: [{ key: 'explanation.reason.low_seed_stability' }],
          },
        },
      }),
    );

    renderApp(['/report']);

    const note = await screen.findByText('Explanation varied across random seeds');
    expect(note).toHaveAttribute('role', 'note');
    expect(screen.getByText('Held for human review')).toBeInTheDocument();
  });

  it('shows the low-warranty notice with percentages, not raw fractions', async () => {
    setLiveReport(
      report({
        recourse: {
          status: 'low_warranty',
          provenance: PROVENANCE,
          reason_keys: [
            {
              key: 'recourse.status.low_warranty',
              params: { min_warranty: 0.8, best_warranty: 0.65, margin: 0.1 },
            },
          ],
          paths: [
            {
              steps: [
                {
                  feature: 'PAY_0',
                  from: 1,
                  to: 0,
                  lead_time_months: 3,
                  cost: 0.24,
                  message: {
                    key: 'path.step.decrease',
                    params: { feature: 'PAY_0', from: 1, to: 0, months: 3 },
                  },
                },
              ],
              cost: 0.24,
              lead_time_months: 3,
              predicted_risk: 0.19,
              warranty: {
                value: 0.65,
                ci_low: 0.43,
                ci_high: 0.82,
                model_shift_validity: 0.65,
                noise_validity: 1,
                n_models: 20,
                n_noise: 200,
              },
              roadmap: [],
            },
          ],
        },
      }),
    );

    renderApp(['/report']);

    const banner = await screen.findByText(
      /No path reaches the 80% warranty target; the best reached 65% at a 10 point margin\./,
    );
    expect(banner).toHaveAttribute('role', 'status');
    expect(screen.queryByText(/0\.8%/)).not.toBeInTheDocument();
  });
});
