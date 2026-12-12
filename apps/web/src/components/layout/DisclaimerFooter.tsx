import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Wordmark } from './BrandMark';

const UTILITY_LINKS = [
  { key: 'shell.footer.methodology', to: '/evidence' },
  { key: 'shell.footer.modelCard', to: '/console?tab=model' },
  { key: 'shell.footer.privacy', to: '/evidence' },
] as const;

function provenanceValue(value: string | undefined): string {
  const trimmed = value?.trim();
  return trimmed && trimmed.length > 0 ? trimmed : '-';
}

/** Persistent on every route: data provenance must never be ambiguous. */
export function DisclaimerFooter() {
  const { t } = useTranslation();
  const bundleId = provenanceValue(import.meta.env.VITE_BUNDLE_ID);
  const modelVersion = provenanceValue(import.meta.env.VITE_MODEL_VERSION);
  const calibratedAt = provenanceValue(import.meta.env.VITE_CALIBRATED_AT);

  return (
    <footer className="border-t border-chrome-border bg-chrome text-on-chrome">
      <div className="mx-auto grid max-w-[var(--cp-container-max)] gap-8 px-[var(--cp-space-gutter)] py-10 md:grid-cols-2">
        <div className="space-y-3">
          <Wordmark tone="dark" size="standard" />
          <p className="max-w-md text-sm text-paper/80">{t('shell.footer.tagline')}</p>
          <p className="max-w-md text-sm text-paper/70">
            {t('shell.disclaimer')} {t('shell.footerNote')}
          </p>
          <p className="font-mono text-xs text-paper/60">
            {t('shell.footer.provenance', {
              bundle: bundleId,
              model: modelVersion,
              calibrated: calibratedAt,
            })}
          </p>
        </div>

        <div className="space-y-4 md:justify-self-end md:text-right">
          <nav aria-label={t('shell.footer.linksLabel')}>
            <ul className="flex flex-wrap gap-x-5 gap-y-2 text-sm md:justify-end">
              {UTILITY_LINKS.map((link) => (
                <li key={link.key}>
                  <Link
                    to={link.to}
                    className="inline-flex min-h-11 items-center text-paper/80 underline-offset-4 hover:text-mint hover:underline"
                  >
                    {t(link.key)}
                  </Link>
                </li>
              ))}
              <li>
                <a
                  href="https://github.com"
                  className="inline-flex min-h-11 items-center text-paper/80 underline-offset-4 hover:text-mint hover:underline"
                >
                  {t('shell.footer.github')}
                </a>
              </li>
            </ul>
          </nav>
          <p className="text-xs text-paper/60">{t('shell.footer.license')}</p>
        </div>
      </div>
    </footer>
  );
}
