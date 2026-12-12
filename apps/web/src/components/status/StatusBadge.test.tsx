import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { CREDPATH_STATUSES } from '../../domain/status';
import { StatusBadge } from './StatusBadge';

describe('StatusBadge', () => {
  it.each(CREDPATH_STATUSES)('shows an icon plus text for %s (never color alone)', (status) => {
    const { container } = render(<StatusBadge status={status} />);

    const badge = container.firstElementChild;
    expect(badge).toBeInTheDocument();
    expect(badge?.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    expect(badge?.querySelector('span')?.textContent?.trim()).not.toBe('');
    expect(badge?.className).toContain('status-');
  });

  it('uses the translated label from the locale file', () => {
    render(<StatusBadge status="rejected_with_path" />);
    expect(screen.getByText('Rejected, with a path')).toBeInTheDocument();
  });
});
