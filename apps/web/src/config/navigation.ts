export interface SurfaceRoute {
  readonly path: string;
  readonly labelKey: string;
}

/**
 * Every top-level surface lives here so the top bar, mobile drawer and router
 * never drift apart, and no label is written in a component.
 */
export const SURFACE_ROUTES: readonly SurfaceRoute[] = [
  { path: '/check', labelKey: 'shell.nav.check' },
  { path: '/console', labelKey: 'shell.nav.console' },
  { path: '/evidence', labelKey: 'shell.nav.evidence' },
];
