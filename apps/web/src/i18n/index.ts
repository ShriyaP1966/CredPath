import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import en from '../locales/en.json';
import hi from '../locales/hi.json';

export const SUPPORTED_LANGUAGES = ['en', 'hi'] as const;
export type SupportedLanguage = (typeof SUPPORTED_LANGUAGES)[number];

const LANGUAGE_STORAGE_KEY = 'credpath.language';
const DEFAULT_LANGUAGE: SupportedLanguage = 'en';

const resources = {
  en: { translation: en },
  hi: { translation: hi },
} as const;

export function isDraftLocale(language: string | undefined): boolean {
  if (!language || !isSupportedLanguage(language)) {
    return false;
  }
  const meta = (resources[language].translation as { _meta?: { status?: string } })._meta;
  return meta?.status === 'draft';
}

function isSupportedLanguage(value: string | null | undefined): value is SupportedLanguage {
  return SUPPORTED_LANGUAGES.some((language) => language === value);
}

function readStoredLanguage(): SupportedLanguage | undefined {
  try {
    const stored = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
    return isSupportedLanguage(stored) ? stored : undefined;
  } catch {
    // Storage can be blocked (private mode / hardened browser); fall through.
    return undefined;
  }
}

function detectBrowserLanguage(): SupportedLanguage | undefined {
  const candidates = navigator.languages ?? [navigator.language];
  for (const candidate of candidates) {
    const base = candidate.split('-')[0];
    if (isSupportedLanguage(base)) {
      return base;
    }
  }
  return undefined;
}

function persistLanguage(language: string): void {
  if (!isSupportedLanguage(language)) {
    return;
  }
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // Persistence is a convenience; the language still applies for this session.
  }
}

const initialLanguage = readStoredLanguage() ?? detectBrowserLanguage() ?? DEFAULT_LANGUAGE;

void i18n.use(initReactI18next).init({
  resources,
  lng: initialLanguage,
  fallbackLng: DEFAULT_LANGUAGE,
  supportedLngs: [...SUPPORTED_LANGUAGES],
  load: 'languageOnly',
  interpolation: { escapeValue: false },
  // Resources are bundled synchronously, so the first render already has text.
  initAsync: false,
});

function applyDocumentLanguage(language: string): void {
  const resolved = isSupportedLanguage(language) ? language : DEFAULT_LANGUAGE;
  document.documentElement.lang = resolved;
  document.documentElement.dir = 'ltr';
}

applyDocumentLanguage(i18n.resolvedLanguage ?? initialLanguage);
i18n.on('languageChanged', (language) => {
  applyDocumentLanguage(language);
  persistLanguage(language);
});

export default i18n;
