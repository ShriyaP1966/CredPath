import { useTranslation } from 'react-i18next';

const TRUST_ITEMS = ['warranty', 'reliability', 'auditChain', 'fairness'] as const;
type TrustItem = (typeof TRUST_ITEMS)[number];

function TrustMicroVisual({ item }: { item: TrustItem }) {
  switch (item) {
    case 'warranty':
      return (
        <svg
          aria-hidden="true"
          viewBox="0 0 220 56"
          className="h-12 w-full max-w-[200px]"
          fill="none"
        >
          <rect
            x="10"
            y="22"
            width="200"
            height="12"
            rx="6"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-line-strong)"
            strokeWidth="1.25"
          />
          <rect
            x="124"
            y="23"
            width="52"
            height="10"
            rx="5"
            fill="var(--cp-color-mint)"
            fillOpacity="0.45"
          />
          <rect x="11" y="23" width="139" height="10" rx="5" fill="var(--cp-color-brand)" />
          <line
            x1="150"
            y1="14"
            x2="150"
            y2="42"
            stroke="var(--cp-color-brand)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <circle
            cx="150"
            cy="28"
            r="5"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-brand)"
            strokeWidth="2.25"
          />
        </svg>
      );

    case 'reliability':
      return (
        <svg
          aria-hidden="true"
          viewBox="0 0 220 56"
          className="h-12 w-full max-w-[200px]"
          fill="none"
        >
          <circle
            cx="26"
            cy="28"
            r="6"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-line-strong)"
            strokeWidth="2"
          />
          <path
            d="M32 28 H76 C92 28 92 14 108 14 H172"
            stroke="var(--cp-color-brand)"
            strokeWidth="2.25"
            strokeLinecap="round"
          />
          <circle cx="184" cy="14" r="8" fill="var(--cp-color-brand)" />
          <path
            d="M180 14 L183 17 L189 11"
            stroke="var(--cp-color-on-brand)"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M32 28 H76 C92 28 92 42 108 42 H172"
            stroke="var(--cp-color-amber)"
            strokeWidth="2.25"
            strokeLinecap="round"
            strokeDasharray="4 3"
          />
          <rect x="176" y="34" width="16" height="16" rx="4" fill="var(--cp-color-amber)" />
          <line
            x1="184"
            y1="38.5"
            x2="184"
            y2="43.5"
            stroke="var(--cp-color-on-amber)"
            strokeWidth="1.75"
            strokeLinecap="round"
          />
          <circle cx="184" cy="46.5" r="1" fill="var(--cp-color-on-amber)" />
        </svg>
      );

    case 'auditChain':
      return (
        <svg
          aria-hidden="true"
          viewBox="0 0 220 56"
          className="h-12 w-full max-w-[200px]"
          fill="none"
        >
          <line
            x1="56"
            y1="28"
            x2="88"
            y2="28"
            stroke="var(--cp-color-brand)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <line
            x1="128"
            y1="28"
            x2="160"
            y2="28"
            stroke="var(--cp-color-brand)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <rect
            x="22"
            y="14"
            width="34"
            height="28"
            rx="6"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-line-strong)"
            strokeWidth="1.75"
          />
          <line
            x1="31"
            y1="25"
            x2="47"
            y2="25"
            stroke="var(--cp-color-line-strong)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <line
            x1="31"
            y1="31"
            x2="43"
            y2="31"
            stroke="var(--cp-color-line-strong)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <rect
            x="88"
            y="14"
            width="40"
            height="28"
            rx="6"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-brand)"
            strokeWidth="1.75"
          />
          <line
            x1="97"
            y1="25"
            x2="119"
            y2="25"
            stroke="var(--cp-color-brand)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <line
            x1="97"
            y1="31"
            x2="113"
            y2="31"
            stroke="var(--cp-color-line-strong)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <rect
            x="160"
            y="14"
            width="36"
            height="28"
            rx="6"
            fill="var(--cp-color-mint)"
            fillOpacity="0.35"
            stroke="var(--cp-color-brand)"
            strokeWidth="2"
          />
          <circle cx="178" cy="28" r="8" fill="var(--cp-color-brand)" />
          <path
            d="M174 28 L177 31 L182.5 25"
            stroke="var(--cp-color-on-brand)"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );

    case 'fairness':
      return (
        <svg
          aria-hidden="true"
          viewBox="0 0 220 56"
          className="h-12 w-full max-w-[200px]"
          fill="none"
        >
          <rect
            x="12"
            y="15"
            width="86"
            height="8"
            rx="4"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-line)"
            strokeWidth="1"
          />
          <rect x="12" y="15" width="68" height="8" rx="4" fill="var(--cp-color-brand)" />
          <rect
            x="12"
            y="33"
            width="86"
            height="8"
            rx="4"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-line)"
            strokeWidth="1"
          />
          <rect x="12" y="33" width="65" height="8" rx="4" fill="var(--cp-color-ink-muted)" />
          <line
            x1="110"
            y1="10"
            x2="110"
            y2="46"
            stroke="var(--cp-color-line-strong)"
            strokeWidth="1.25"
            strokeDasharray="3 3"
          />
          <rect
            x="122"
            y="15"
            width="86"
            height="8"
            rx="4"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-line)"
            strokeWidth="1"
          />
          <rect x="122" y="15" width="66" height="8" rx="4" fill="var(--cp-color-brand)" />
          <rect
            x="122"
            y="33"
            width="86"
            height="8"
            rx="4"
            fill="var(--cp-color-surface)"
            stroke="var(--cp-color-line)"
            strokeWidth="1"
          />
          <rect x="122" y="33" width="64" height="8" rx="4" fill="var(--cp-color-ink-muted)" />
        </svg>
      );
  }
}

/**
 * Full-width recessed band containing the 2x2 "Built to be checked" bento grid
 * with a compact recessed top header strip holding each framed micro-visual.
 */
export function TrustBentoGrid() {
  const { t } = useTranslation();

  return (
    <section
      aria-labelledby="trust-heading"
      className="-mx-[var(--cp-space-gutter)] border-y border-line bg-surface-subtle px-[var(--cp-space-gutter)] py-10 sm:py-12"
    >
      <div className="mx-auto max-w-[var(--cp-container-max)] space-y-6">
        <h2 id="trust-heading" className="text-2xl font-semibold text-ink">
          {t('home.trust.title')}
        </h2>

        <div className="grid gap-4 md:grid-cols-2">
          {TRUST_ITEMS.map((item) => (
            <div
              key={item}
              className="flex flex-col overflow-hidden rounded-card border border-line bg-surface [box-shadow:var(--cp-card-top-highlight)]"
            >
              <div
                aria-hidden="true"
                className="flex h-24 items-center justify-center border-b border-line bg-surface-recessed px-5 py-3"
              >
                <div className="flex items-center justify-center rounded-control border border-line bg-surface px-4 py-2">
                  <TrustMicroVisual item={item} />
                </div>
              </div>
              <div className="p-5">
                <h3 className="text-base font-semibold text-ink">
                  {t(`home.trust.${item}.title`)}
                </h3>
                <p className="mt-1.5 text-sm text-ink-muted">{t(`home.trust.${item}.body`)}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
