import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { LoadingSkeleton } from './LoadingSkeleton';

describe('LoadingSkeleton', () => {
  it('renders with role="status", aria-live="polite", and localized loading text', () => {
    render(<LoadingSkeleton lines={3} cards={2} />);

    const status = screen.getByRole('status', { name: 'Loading...' });
    expect(status).toHaveAttribute('aria-live', 'polite');
    expect(status).toHaveAttribute('aria-busy', 'true');
    expect(status).toHaveTextContent('Loading...');
  });
});
