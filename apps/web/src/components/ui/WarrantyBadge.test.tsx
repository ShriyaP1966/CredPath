import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { WarrantyBadge } from './WarrantyBadge';

describe('WarrantyBadge', () => {
  it('renders percentage with its 95% confidence interval and assumed-noise framing', async () => {
    const user = userEvent.setup();
    render(<WarrantyBadge level="high" score={0.82} ci={[0.74, 0.89]} />);

    const trigger = screen.getByRole('button', { name: /Strong warranty/i });
    expect(trigger).toHaveTextContent('Strong warranty (82%, 95% CI: 74–89%)');

    await user.click(trigger);
    const region = screen.getByRole('region', { name: 'Warranty explanation' });
    expect(region).toHaveTextContent(/estimated robustness under an assumed noise model/i);
    expect(region).toHaveTextContent(/real measurement error may differ/i);
    expect(region).toHaveTextContent(/not a guarantee/i);
    expect(region).toHaveTextContent('74% to 89%');
  });

  it('renders a pending interval state instead of a bare percentage when ci is missing', async () => {
    const user = userEvent.setup();
    render(<WarrantyBadge level="medium" score={0.68} />);

    const trigger = screen.getByRole('button', { name: /Moderate warranty/i });
    expect(trigger).toHaveTextContent(/pending interval/i);
    expect(trigger).not.toHaveTextContent(/68%/);

    await user.click(trigger);
    const region = screen.getByRole('region', { name: 'Warranty explanation' });
    expect(region).toHaveTextContent(/estimated robustness under an assumed noise model/i);
    expect(region).toHaveTextContent(/confidence interval is pending/i);
    expect(region).not.toHaveTextContent(/68%/);
  });
});
