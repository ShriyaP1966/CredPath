import { useTranslation } from 'react-i18next';
import { SUPPORTED_LANGUAGES, type SupportedLanguage } from '../../i18n';

const LANGUAGE_LABEL_KEYS: Record<SupportedLanguage, string> = {
  en: 'shell.language.en',
  hi: 'shell.language.hi',
};

export function LanguageSwitcher({ tone = 'light' }: { tone?: 'light' | 'dark' }) {
  const { t, i18n } = useTranslation();
  const activeLanguage = (i18n.resolvedLanguage ?? 'en') as SupportedLanguage;
  const isDark = tone === 'dark';

  return (
    <div
      role="group"
      aria-label={t('shell.language.label')}
      className={`flex items-center gap-1 rounded-pill border p-1 ${
        isDark ? 'border-chrome-border bg-chrome' : 'border-line bg-canvas'
      }`}
    >
      {SUPPORTED_LANGUAGES.map((language) => {
        const isActive = activeLanguage === language;
        return (
          <button
            key={language}
            type="button"
            lang={language}
            aria-pressed={isActive}
            onClick={() => {
              void i18n.changeLanguage(language);
            }}
            className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-pill border px-3 text-sm font-medium transition-colors ${
              isActive
                ? isDark
                  ? 'border-brand bg-chrome-active text-on-chrome'
                  : 'border-brand bg-surface text-ink'
                : isDark
                  ? 'border-transparent text-on-chrome/80 hover:bg-chrome-active/60 hover:text-on-chrome'
                  : 'border-transparent text-ink-muted hover:bg-surface hover:text-ink'
            }`}
          >
            {t(LANGUAGE_LABEL_KEYS[language])}
          </button>
        );
      })}
    </div>
  );
}
