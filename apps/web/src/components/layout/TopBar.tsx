import { useEffect, useId, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { SURFACE_ROUTES } from '../../config/navigation';
import { BrandMark, Wordmark } from './BrandMark';
import { LanguageSwitcher } from './LanguageSwitcher';
import { ThemeToggle } from './ThemeToggle';

const NAV_LINK_BASE =
  'inline-flex min-h-11 items-center border-b-2 px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus';
const NAV_LINK_ACTIVE = 'border-brand text-on-chrome font-semibold';
const NAV_LINK_IDLE =
  'border-transparent text-on-chrome/80 hover:border-chrome-border hover:text-on-chrome';

function useActiveRoute() {
  const { pathname } = useLocation();
  return (path: string): boolean => {
    if (path === '/console') {
      return pathname === '/console' || pathname === '/fairness';
    }
    return pathname === path;
  };
}

export function TopBar() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const drawerId = useId();
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const isActive = useActiveRoute();
  const { pathname, search } = useLocation();

  useEffect(() => {
    setOpen(false);
  }, [pathname, search]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        menuButtonRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open]);

  return (
    <header className="border-b border-chrome-border bg-chrome text-on-chrome">
      <div className="mx-auto flex min-h-[var(--cp-topbar-height)] w-full max-w-[var(--cp-container-max)] flex-wrap items-center gap-x-3 gap-y-2 px-[var(--cp-space-gutter)] py-2">
        <Link
          to="/"
          aria-label={t('app.name')}
          className="inline-flex min-h-11 items-center rounded-control"
        >
          <span className="hidden sm:inline-flex">
            <Wordmark tone="dark" />
          </span>
          <span className="sm:hidden">
            <BrandMark tone="dark" size="standard" />
          </span>
        </Link>

        <nav aria-label={t('shell.nav.label')} className="hidden min-w-0 flex-1 md:block">
          <ul className="flex flex-wrap items-center justify-center gap-1">
            <li>
              <Link
                to="/"
                aria-current={isActive('/') ? 'page' : undefined}
                className={`${NAV_LINK_BASE} ${isActive('/') ? NAV_LINK_ACTIVE : NAV_LINK_IDLE}`}
              >
                {t('shell.nav.home')}
              </Link>
            </li>
            {SURFACE_ROUTES.map((route) => {
              const active = isActive(route.path);
              return (
                <li key={route.path}>
                  <Link
                    to={route.path}
                    aria-current={active ? 'page' : undefined}
                    className={`${NAV_LINK_BASE} ${active ? NAV_LINK_ACTIVE : NAV_LINK_IDLE}`}
                  >
                    {t(route.labelKey)}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="ms-auto flex items-center gap-2">
          <Link
            to="/demo"
            className="hidden min-h-11 items-center rounded-pill bg-brand px-4 text-sm font-semibold text-on-brand transition-colors hover:bg-brand-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus sm:inline-flex"
          >
            {t('shell.tryDemo')}
          </Link>
          <div className="hidden sm:block">
            <LanguageSwitcher tone="dark" />
          </div>
          <div className="hidden sm:block">
            <ThemeToggle />
          </div>
          <button
            ref={menuButtonRef}
            type="button"
            aria-expanded={open}
            aria-controls={drawerId}
            onClick={() => setOpen((prev) => !prev)}
            className="inline-flex size-11 items-center justify-center rounded-control text-paper hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-mint md:hidden"
          >
            <span className="sr-only">{t('shell.menu.label')}</span>
            <svg aria-hidden="true" viewBox="0 0 24 24" className="size-6" fill="none">
              <path
                d={open ? 'M6 6l12 12M18 6L6 18' : 'M4 7h16M4 12h16M4 17h16'}
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
              />
            </svg>
          </button>
        </div>

        {open ? (
          <div
            id={drawerId}
            className="cp-enter motion-reduce:animate-none basis-full border-t border-white/10 pb-3 pt-3 md:hidden"
          >
            <nav aria-label={t('shell.nav.mobileLabel')}>
              <ul className="grid grid-cols-2 gap-1">
                <li>
                  <Link
                    to="/"
                    aria-current={isActive('/') ? 'page' : undefined}
                    className={`inline-flex min-h-11 w-full items-center rounded-control px-3 text-sm font-medium ${
                      isActive('/') ? NAV_LINK_ACTIVE : NAV_LINK_IDLE
                    }`}
                  >
                    {t('shell.nav.home')}
                  </Link>
                </li>
                {SURFACE_ROUTES.map((route) => (
                  <li key={route.path}>
                    <Link
                      to={route.path}
                      aria-current={isActive(route.path) ? 'page' : undefined}
                      className={`inline-flex min-h-11 w-full items-center rounded-control px-3 text-sm font-medium ${
                        isActive(route.path) ? NAV_LINK_ACTIVE : NAV_LINK_IDLE
                      }`}
                    >
                      {t(route.labelKey)}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Link
                to="/demo"
                className="inline-flex min-h-11 flex-1 items-center justify-center rounded-pill bg-brand px-4 text-sm font-semibold text-on-brand transition-colors hover:bg-brand-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
              >
                {t('shell.tryDemo')}
              </Link>
              <LanguageSwitcher tone="dark" />
              <ThemeToggle />
            </div>
          </div>
        ) : null}
      </div>
    </header>
  );
}
