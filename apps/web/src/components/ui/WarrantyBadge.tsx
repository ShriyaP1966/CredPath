import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { WarrantyLevel } from '../../api/types';

const WARRANTY_STYLES: Record<WarrantyLevel, string> = {
  high: 'border-status-approved-border bg-status-approved-bg text-status-approved-fg',
  medium:
    'border-status-approved-verified-border bg-status-approved-verified-bg text-status-approved-verified-fg',
  low: 'border-status-review-border bg-status-review-bg text-status-review-fg',
  none: 'border-status-rejected-no-path-border bg-status-rejected-no-path-bg text-status-rejected-no-path-fg',
};

function WarrantyIcon({ level }: { level: WarrantyLevel }) {
  switch (level) {
    case 'high':
      return (
        <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4 shrink-0" fill="none">
          <path
            d="M8 1.5L13.5 3.8V7.8C13.5 11.1 11.1 13.7 8 14.5C4.9 13.7 2.5 11.1 2.5 7.8V3.8L8 1.5Z"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <path
            d="M5.5 8L7.2 9.7L10.7 6.2"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case 'medium':
      return (
        <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4 shrink-0" fill="none">
          <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.5" />
          <path d="M5.5 8H10.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        </svg>
      );
    case 'low':
      return (
        <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4 shrink-0" fill="none">
          <path
            d="M8 2L14 13H2L8 2Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
          <path d="M8 6.5V9.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
          <circle cx="8" cy="11.5" r="0.75" fill="currentColor" />
        </svg>
      );
    case 'none':
      return (
        <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4 shrink-0" fill="none">
          <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.5" />
          <path
            d="M5.5 5.5L10.5 10.5M10.5 5.5L5.5 10.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      );
  }
}

export interface WarrantyBadgeProps {
  level: WarrantyLevel;
  score: number;
  ci?: [number, number];
  infoOnly?: boolean;
}

/**
 * Conveys warranty reliability with icon + text + color, plus an accessible
 * disclosure popover (closes on Escape and returns focus to the trigger).
 */
export function WarrantyBadge({ level, score, ci, infoOnly = false }: WarrantyBadgeProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const popoverId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onPointerDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('mousedown', onPointerDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('mousedown', onPointerDown);
    };
  }, [open]);

  const percent = Math.round(score * 100);
  const hasCi = ci !== undefined && Number.isFinite(ci[0]) && Number.isFinite(ci[1]);
  const low = hasCi ? Math.round(ci[0] * 100) : undefined;
  const high = hasCi ? Math.round(ci[1] * 100) : undefined;

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls={popoverId}
        onClick={() => setOpen((prev) => !prev)}
        className={
          infoOnly
            ? 'inline-flex min-h-11 items-center rounded-control px-2 text-xs font-semibold text-brand underline underline-offset-4 hover:text-brand-strong'
            : `inline-flex min-h-11 items-center gap-2 rounded-pill border px-3 py-1.5 text-sm font-medium transition-[background-color,border-color,color] duration-200 ease-out ${WARRANTY_STYLES[level]}`
        }
      >
        {infoOnly ? (
          <span>{t('warranty.infoTrigger')}</span>
        ) : (
          <>
            <WarrantyIcon level={level} />
            <span>
              {hasCi
                ? t(`warranty.${level}.label`, { percent, low, high })
                : t(`warranty.${level}.labelPending`)}
            </span>
            <span aria-hidden="true" className="text-xs underline">
              {t('warranty.infoTrigger')}
            </span>
          </>
        )}
      </button>

      {open ? (
        <div
          id={popoverId}
          role="region"
          aria-label={t('warranty.popoverLabel')}
          className="cp-enter motion-reduce:animate-none mt-2 w-full max-w-sm rounded-md border border-line-strong bg-surface p-3 text-sm text-ink shadow-card sm:absolute sm:left-0 sm:z-20 sm:w-80"
        >
          <p className="font-semibold text-ink">{t(`warranty.${level}.title`)}</p>
          <p className="mt-1 text-ink-muted">
            {hasCi
              ? t(`warranty.${level}.description`, { percent, low, high })
              : t('warranty.descriptionPending')}
          </p>
          <p className="mt-2 text-xs text-ink-subtle">
            {hasCi ? t('warranty.rangeLabel', { low, high }) : t('warranty.rangeLabelPending')}
          </p>
        </div>
      ) : null}
    </div>
  );
}
