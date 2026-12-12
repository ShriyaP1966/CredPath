import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { credPathApi } from '../api/client';
import type { DecisionReport, SchemaResponse } from '../api/types';
import { renderApp } from '../test/render';

const EMPTY_SCHEMA: SchemaResponse = {
  dataset_id: 'test',
  version: '1.0.0',
  features: [],
};

describe('ReportPage reliability gate and low_warranty notices', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('visibly renders reliability_note_key on the decision tab when status is review', async () => {
    const report: DecisionReport = {
      id: 'dec-review-1',
      created_at: '2026-12-12T10:00:00Z',
      status: 'review',
      score: 0.49,
      threshold: 0.5,
      summary_key: 'status.review.description',
      reliability_note_key: 'report.warranty.verifying',
      review_requested: false,
      inputs: { balance: 10000 },
      reasons: [],
      recourse_paths: [],
    };

    vi.spyOn(credPathApi, 'getDecision').mockResolvedValue(report);
    vi.spyOn(credPathApi, 'getSchema').mockResolvedValue(EMPTY_SCHEMA);

    renderApp(['/report/dec-review-1']);

    const note = await screen.findByRole('note');
    expect(note).toHaveTextContent('Reliability gate: held while reasoning is checked');
  });

  it('visibly renders reliability_note_key on the decision tab when review_requested is true', async () => {
    const report: DecisionReport = {
      id: 'dec-review-2',
      created_at: '2026-12-12T10:00:00Z',
      status: 'rejected_with_path',
      score: 0.42,
      threshold: 0.5,
      summary_key: 'status.rejected_with_path.description',
      reliability_note_key: 'report.review.confirmed',
      review_requested: true,
      inputs: { balance: 10000 },
      reasons: [],
      recourse_paths: [],
    };

    vi.spyOn(credPathApi, 'getDecision').mockResolvedValue(report);
    vi.spyOn(credPathApi, 'getSchema').mockResolvedValue(EMPTY_SCHEMA);

    renderApp(['/report/dec-review-2']);

    const note = await screen.findByRole('note');
    expect(note).toHaveTextContent('A human review has been requested for this decision.');
  });

  it('prominently renders recourse.status.low_warranty when recourse_status is low_warranty', async () => {
    const report: DecisionReport = {
      id: 'dec-low-warranty-1',
      created_at: '2026-12-12T10:00:00Z',
      status: 'rejected_with_path',
      score: 0.35,
      threshold: 0.5,
      summary_key: 'status.rejected_with_path.description',
      review_requested: false,
      inputs: { balance: 12000 },
      reasons: [],
      recourse_status: 'low_warranty',
      recourse_reason_keys: [
        {
          key: 'recourse.status.low_warranty',
          params: { min_warranty: 80, best_warranty: 58, margin: 10 },
        },
      ],
      recourse_paths: [
        {
          id: 'path-low',
          title_key: 'report.paths.pathLabel',
          steps: [],
          estimated_months: 6,
          effort_level: 'high',
          warranty_level: 'low',
          warranty_score: 0.58,
          warranty_ci: [0.49, 0.67],
          verification_status: 'verified',
        },
      ],
    };

    vi.spyOn(credPathApi, 'getDecision').mockResolvedValue(report);
    vi.spyOn(credPathApi, 'getSchema').mockResolvedValue(EMPTY_SCHEMA);

    renderApp(['/report/dec-low-warranty-1']);

    const statusBanner = await screen.findByText(
      /No path reaches the 80% warranty target; the best reached 58% at a 10 point margin\./,
    );
    expect(statusBanner).toHaveAttribute('role', 'status');
  });
});
