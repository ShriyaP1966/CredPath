import type { ComponentType } from 'react';
import type { CredPathStatus } from '../../domain/status';

const SVG_PROPS = {
  viewBox: '0 0 20 20',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
  focusable: 'false',
  className: 'size-5 shrink-0',
} as const;

function ApprovedIcon() {
  return (
    <svg {...SVG_PROPS}>
      <circle cx="10" cy="10" r="7.5" />
      <path d="m6.5 10 2.4 2.4 4.6-4.8" />
    </svg>
  );
}

function ApprovedVerifiedIcon() {
  return (
    <svg {...SVG_PROPS}>
      <path d="M10 2.8 16 5v4.4c0 3.6-2.4 6.6-6 7.8-3.6-1.2-6-4.2-6-7.8V5l6-2.2Z" />
      <path d="m7 9.8 2.1 2.1 4-4.2" />
    </svg>
  );
}

function ReviewIcon() {
  return (
    <svg {...SVG_PROPS}>
      <circle cx="10" cy="10" r="7.5" />
      <path d="M10 5.8V10l2.8 1.8" />
    </svg>
  );
}

function RejectedWithPathIcon() {
  return (
    <svg {...SVG_PROPS}>
      <path d="M4 7h7.5a4 4 0 0 1 0 8H7" />
      <path d="m7 4-3 3 3 3" />
    </svg>
  );
}

function RejectedNoPathIcon() {
  return (
    <svg {...SVG_PROPS}>
      <circle cx="10" cy="10" r="7.5" />
      <path d="m7.2 7.2 5.6 5.6M12.8 7.2l-5.6 5.6" />
    </svg>
  );
}

export const STATUS_ICONS: Record<CredPathStatus, ComponentType> = {
  approved: ApprovedIcon,
  approved_verified: ApprovedVerifiedIcon,
  review: ReviewIcon,
  rejected_with_path: RejectedWithPathIcon,
  rejected_no_path: RejectedNoPathIcon,
};
