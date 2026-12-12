import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderApp } from '../test/render';

describe('information pages', () => {
  it.each([
    ['/methodology', 'How Recourse Warranty works', 'What the warranty measures'],
    ['/model-card', 'CredPath scoring and recourse summary', 'Intended use and scope'],
    [
      '/privacy',
      'Data minimization and security controls',
      'Data minimization (DPDP-minded hygiene)',
    ],
  ])('renders %s with translated headings and semantic structure', async (path, title, section) => {
    const { container } = renderApp([path]);

    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: section })).toBeInTheDocument();
    expect(container.querySelector('article')).not.toBeNull();
  });
});
