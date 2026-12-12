import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

type BrandTone = 'light' | 'dark';
type BrandSize = 'compact' | 'standard';

const MARK_SIZE: Record<BrandSize, string> = {
  compact: 'size-6',
  standard: 'size-8',
};

/**
 * CredPath mark: a closed C (the credit decision) with an amber arrow
 * leaving through the gap (the tested path forward). The arrow is never
 * recolored to red or green.
 */
export function BrandMark({
  tone = 'light',
  size = 'compact',
}: {
  tone?: BrandTone;
  size?: BrandSize;
}) {
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-[22%] bg-chrome ${MARK_SIZE[size]} ${
        tone === 'dark' ? 'ring-1 ring-mint/40' : ''
      }`}
    >
      <svg viewBox="0 0 64 64" aria-hidden="true" focusable="false" className="size-full">
        <path
          d="M45 19.4A18 18 0 1 0 45 44.6"
          fill="none"
          className="stroke-mint"
          strokeWidth="6"
          strokeLinecap="round"
        />
        <path
          d="M30 32h24M48 25l7 7-7 7"
          fill="none"
          className="stroke-amber"
          strokeWidth="6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}

export function Wordmark({
  tone = 'light',
  size = 'compact',
}: {
  tone?: BrandTone;
  size?: BrandSize;
}) {
  const { t } = useTranslation();
  return (
    <span
      className={`inline-flex items-center gap-2 font-display font-semibold tracking-[-0.02em] ${
        size === 'compact' ? 'text-lg' : 'text-xl'
      }`}
    >
      <BrandMark tone={tone} size={size} />
      <span>
        <span className={tone === 'dark' ? 'text-paper' : 'text-ink'}>{t('brand.cred')}</span>
        <span className={tone === 'dark' ? 'text-mint' : 'text-brand'}>{t('brand.path')}</span>
      </span>
    </span>
  );
}

export function BrandLockup({
  tone = 'light',
  size = 'compact',
  trailing,
}: {
  tone?: BrandTone;
  size?: BrandSize;
  trailing?: ReactNode;
}) {
  return (
    <span className="inline-flex items-center gap-2">
      <Wordmark tone={tone} size={size} />
      {trailing}
    </span>
  );
}
