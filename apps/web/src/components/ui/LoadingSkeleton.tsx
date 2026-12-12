import { useTranslation } from 'react-i18next';

export interface LoadingSkeletonProps {
  lines?: number;
  cards?: number;
  className?: string;
}

/**
 * Lightweight accessible loading skeleton using design tokens.
 * Respects `prefers-reduced-motion` via global CSS in styles/index.css.
 */
export function LoadingSkeleton({ lines = 3, cards = 0, className = '' }: LoadingSkeletonProps) {
  const { t } = useTranslation();

  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      aria-label={t('common.loading')}
      className={`space-y-3 ${className}`}
    >
      <span className="sr-only">{t('common.loading')}</span>
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={`line-${index}`}
          className={`cp-skeleton motion-reduce:animate-none h-4 rounded-control bg-surface-subtle ${
            index === 0 ? 'w-2/5' : index % 2 === 1 ? 'w-full' : 'w-4/5'
          }`}
        />
      ))}
      {cards > 0 ? (
        <div className="grid gap-3 pt-1 sm:grid-cols-2">
          {Array.from({ length: cards }, (_, index) => (
            <div
              key={`card-${index}`}
              className="cp-skeleton motion-reduce:animate-none h-28 rounded-card border border-line bg-surface-subtle"
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}
