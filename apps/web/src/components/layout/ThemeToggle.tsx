import { useTranslation } from 'react-i18next';
import { useTheme, type Theme } from '../../hooks/useTheme';

const THEME_OPTIONS: readonly { value: Theme; labelKey: string }[] = [
  { value: 'light', labelKey: 'shell.theme.light' },
  { value: 'dark', labelKey: 'shell.theme.dark' },
];

function SunIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="size-4" fill="none">
      <circle cx="12" cy="12" r="4" stroke="currentColor" strokeWidth="2" />
      <path
        d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

function MoonIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="size-4" fill="none">
      <path
        d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function ThemeToggle() {
  const { t } = useTranslation();
  const { theme, selectTheme } = useTheme();

  return (
    <div
      role="group"
      aria-label={t('shell.theme.label')}
      className="flex items-center gap-1 rounded-pill border border-chrome-border bg-chrome p-1"
    >
      {THEME_OPTIONS.map((option) => {
        const isActive = theme === option.value;
        return (
          <button
            key={option.value}
            type="button"
            aria-label={t(option.labelKey)}
            aria-pressed={isActive}
            onClick={() => selectTheme(option.value)}
            className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-pill border px-3 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
              isActive
                ? 'border-brand bg-chrome-active text-on-chrome'
                : 'border-transparent text-on-chrome/80 hover:bg-chrome-active/60 hover:text-on-chrome'
            }`}
          >
            {option.value === 'light' ? <SunIcon /> : <MoonIcon />}
          </button>
        );
      })}
    </div>
  );
}
