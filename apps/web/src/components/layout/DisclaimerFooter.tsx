import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../../api/client';
import { Wordmark } from './BrandMark';

const UTILITY_LINKS = [
  { key: 'shell.footer.methodology', to: '/methodology' },
  { key: 'shell.footer.modelCard', to: '/model-card' },
  { key: 'shell.footer.privacy', to: '/privacy' },
] as const;

/** Persistent on every route: data provenance must never be ambiguous. */
export function DisclaimerFooter() {
  const { t } = useTranslation();
  const versionQuery = useQuery({
    queryKey: ['version'],
    queryFn: credPathApi.getVersion,
    retry: false,
  });

  const versionData = versionQuery.data;
  const rawHash = versionData?.bundle_hash?.trim();
  const bundleHash = rawHash && rawHash.length > 0 ? rawHash.slice(0, 12) : undefined;
  const modelVersion = (versionData?.model_version ?? versionData?.version)?.trim() || undefined;
  const calibratedValue =
    versionData?.calibrated !== undefined
      ? typeof versionData.calibrated === 'boolean'
        ? versionData.calibrated
          ? t('shell.footer.calibratedYes')
          : t('shell.footer.calibratedNo')
        : String(versionData.calibrated).trim() || undefined
      : undefined;
  const showProvenance = Boolean(bundleHash && modelVersion && calibratedValue);

  return (
    <footer className="border-t border-chrome-border bg-chrome text-on-chrome">
      <div className="mx-auto grid max-w-[var(--cp-container-max)] gap-8 px-[var(--cp-space-gutter)] py-10 md:grid-cols-2">
        <div className="space-y-3">
          <Wordmark tone="dark" size="standard" />
          <p className="max-w-md text-sm text-paper/80">{t('shell.footer.tagline')}</p>
          <p className="max-w-md text-sm text-paper/70">
            {t('shell.disclaimer')} {t('shell.footerNote')}
          </p>
          {showProvenance ? (
            <p className="font-mono text-xs text-paper/60">
              {t('shell.footer.provenance', {
                bundle: bundleHash,
                model: modelVersion,
                calibrated: calibratedValue,
              })}
            </p>
          ) : null}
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
