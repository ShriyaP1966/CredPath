import type { ReactNode } from 'react';

export interface ScrollableTableProps {
  ariaLabel: string;
  children: ReactNode;
}

/**
 * Wraps wide data tables so narrow viewports and 400% zoom never cause
 * page-level horizontal scrolling. Keyboard users can focus and scroll horizontally.
 */
export function ScrollableTable({ ariaLabel, children }: ScrollableTableProps) {
  return (
    <div
      // Keyboard users need tabIndex={0} on overflow-x-auto regions to scroll wide tables (WCAG 2.1.1).
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      role="region"
      aria-label={ariaLabel}
      className="w-full overflow-x-auto rounded-md border border-line bg-surface"
    >
      {children}
    </div>
  );
}
