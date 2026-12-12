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
      className={`flex items-center gap-1 rounded-pill p-1 ${
        isDark ? 'bg-white/10 ring-1 ring-white/15' : 'border border-line bg-canvas'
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
            className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-pill px-3 text-sm font-medium transition-colors ${
              isActive
                ? 'bg-mint text-on-mint'
                : isDark
                  ? 'text-paper hover:bg-white/10'
                  : 'text-ink-muted hover:bg-surface hover:text-ink'
            }`}
          >
            {t(LANGUAGE_LABEL_KEYS[language])}
          </button>
        );
      })}
    </div>
  );
}
