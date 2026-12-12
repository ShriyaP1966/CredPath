import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { renderApp } from '../test/render';

describe('lender console', () => {
  it('replaces the horizontal tab bar with the Console view dropdown and switches views', async () => {
    const user = userEvent.setup();
    renderApp(['/console']);

    expect(
      screen.queryByRole('navigation', { name: 'Console sections' }),
    ).not.toBeInTheDocument();

    const viewSelect = await screen.findByLabelText('Console view');
    const options = Array.from((viewSelect as HTMLSelectElement).options).map((o) => o.textContent);
    expect(options).toEqual([
      'Review Queue',
      'All Decisions',
      'Fairness & Recourse Parity',
      'Audit Chain & Replay',
      'Model Info',
    ]);
    expect((viewSelect as HTMLSelectElement).value).toBe('all');
    expect(screen.getByRole('heading', { level: 2, name: 'Recent decisions' })).toBeInTheDocument();

    await user.selectOptions(viewSelect, 'queue');
    expect(screen.getByRole('heading', { level: 2, name: 'Review Queue' })).toBeInTheDocument();

    await user.selectOptions(viewSelect, 'fairness');
    expect(
      screen.getByRole('heading', { level: 2, name: 'Fairness across groups' }),
    ).toBeInTheDocument();

    await user.selectOptions(viewSelect, 'audit');
    expect(
      screen.getByRole('heading', { level: 2, name: 'Audit chain verification' }),
    ).toBeInTheDocument();

    await user.selectOptions(viewSelect, 'model');
    expect(screen.getByRole('heading', { level: 2, name: 'Model information' })).toBeInTheDocument();
  });

  it('opens Fairness & Recourse Parity when visiting /fairness or /console?tab=fairness', async () => {
    renderApp(['/fairness']);
    const fairnessSelect = await screen.findByLabelText('Console view');
    expect((fairnessSelect as HTMLSelectElement).value).toBe('fairness');
    expect(
      screen.getByRole('heading', { level: 2, name: 'Fairness across groups' }),
    ).toBeInTheDocument();

    renderApp(['/console?tab=fairness']);
    const querySelects = await screen.findAllByLabelText('Console view');
    expect((querySelects[1] as HTMLSelectElement).value).toBe('fairness');
  });
});
