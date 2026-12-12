import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import i18n from '../../i18n';
import { THEME_STORAGE_KEY } from '../../hooks/useTheme';
import { renderApp } from '../../test/render';

afterEach(async () => {
  await i18n.changeLanguage('en');
  window.localStorage.removeItem(THEME_STORAGE_KEY);
  document.documentElement.removeAttribute('data-theme');
  document.documentElement.classList.remove('dark');
  vi.restoreAllMocks();
});

describe('application shell', () => {
  it('renders a skip link that targets the main landmark', () => {
    renderApp();

    const skipLink = screen.getByRole('link', { name: 'Skip to main content' });
    expect(skipLink).toHaveAttribute('href', '#main-content');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content');
  });

  it('is the first tab stop and exposes the top bar and disclaimer footer', async () => {
    const user = userEvent.setup();
    renderApp();

    await user.tab();
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveFocus();

    expect(screen.getByRole('banner')).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Primary navigation' })).toBeInTheDocument();
    expect(screen.getByRole('contentinfo')).toHaveTextContent(
      'Public/synthetic data, demonstration only.',
    );
  });

  it('switches language, updates the document lang attribute and the title', async () => {
    const user = userEvent.setup();
    renderApp();

    expect(document.documentElement.lang).toBe('en');
    expect(
      screen.getByRole('heading', { level: 1, name: /Every decision explained/ }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'हिन्दी' }));

    await screen.findByRole('heading', { level: 1, name: /हर निर्णय समझाया गया/ });
    expect(document.documentElement.lang).toBe('hi');
    expect(screen.getByRole('button', { name: 'हिन्दी' })).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(document.title).toContain('हर निर्णय समझाया गया'));
  });

  it('renders a translated not-found page inside the shell', () => {
    renderApp(['/does-not-exist']);

    expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/');
    expect(screen.getByRole('contentinfo')).toBeInTheDocument();
  });

  it('renders 4 primary nav links, removes redundant demo chrome, and orders header utilities', () => {
    renderApp();

    const nav = screen.getByRole('navigation', { name: 'Primary navigation' });
    const navLinks = within(nav).getAllByRole('link');
    expect(navLinks.map((link) => link.textContent)).toEqual([
      'Home',
      'Apply',
      'Lender console',
      'Evidence',
    ]);

    const banner = screen.getByRole('banner');
    expect(within(banner).queryByText('Demo mode')).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Demo mode: public\/synthetic applicants only/i),
    ).not.toBeInTheDocument();

    const tryDemo = within(banner).getByRole('link', { name: 'Try the demo' });
    const languageGroup = within(banner).getByRole('group', { name: 'Language' });
    const themeGroup = within(banner).getByRole('group', { name: 'Theme' });

    expect(
      tryDemo.compareDocumentPosition(languageGroup) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      languageGroup.compareDocumentPosition(themeGroup) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it('initializes theme from system preference, syncs until clicked, and persists manual choice', async () => {
    let darkMatches = true;
    const listeners = new Set<(event: MediaQueryListEvent) => void>();

    vi.stubGlobal(
      'matchMedia',
      vi.fn().mockImplementation(() => ({
        get matches() {
          return darkMatches;
        },
        media: '(prefers-color-scheme: dark)',
        addEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => {
          listeners.add(cb);
        },
        removeEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => {
          listeners.delete(cb);
        },
      })),
    );

    const user = userEvent.setup();
    renderApp();

    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    expect(screen.getByRole('button', { name: 'Dark mode' })).toHaveAttribute('aria-pressed', 'true');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();

    act(() => {
      darkMatches = false;
      for (const listener of listeners) {
        listener({ matches: false } as MediaQueryListEvent);
      }
    });

    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
    expect(screen.getByRole('button', { name: 'Light mode' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );

    await user.click(screen.getByRole('button', { name: 'Dark mode' }));
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark');

    act(() => {
      darkMatches = false;
      for (const listener of listeners) {
        listener({ matches: false } as MediaQueryListEvent);
      }
    });

    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
  });

  it('closes the mobile navigation drawer on Escape and returns focus to the menu button', async () => {
    const user = userEvent.setup();
    renderApp();

    const menuButton = screen.getByRole('button', { name: 'Open navigation menu' });
    expect(menuButton).toHaveAttribute('aria-expanded', 'false');

    await user.click(menuButton);
    expect(menuButton).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('navigation', { name: 'Mobile navigation' })).toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(menuButton).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('navigation', { name: 'Mobile navigation' })).not.toBeInTheDocument();
    expect(menuButton).toHaveFocus();
  });
});
