import { useId, useState, type ReactNode } from 'react';

export interface AccordionProps {
  title: string;
  defaultOpen?: boolean;
  children: ReactNode;
}

/** Accessible disclosure panel with visible focus and keyboard toggle. */
export function Accordion({ title, defaultOpen = false, children }: AccordionProps) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();

  return (
    <div className="rounded-md border border-line bg-surface">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((prev) => !prev)}
        className="flex min-h-11 w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm font-medium text-ink transition-colors hover:bg-canvas"
      >
        <span>{title}</span>
        <svg
          aria-hidden="true"
          viewBox="0 0 16 16"
          className={`h-4 w-4 shrink-0 text-ink-muted transition-transform ${open ? 'rotate-180' : ''}`}
          fill="none"
        >
          <path
            d="M4 6L8 10L12 6"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
      {open ? (
        <div
          id={panelId}
          className="cp-enter motion-reduce:animate-none border-t border-line px-4 py-3 text-sm text-ink-muted"
        >
          {children}
        </div>
      ) : null}
    </div>
  );
}
