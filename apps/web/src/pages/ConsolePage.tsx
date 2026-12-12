import { useMutation, useQuery } from '@tanstack/react-query';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { credPathApi } from '../api/client';
import { CREDPATH_STATUSES, type CredPathStatus } from '../domain/status';
import { StatusBadge } from '../components/status/StatusBadge';
import { ScrollableTable } from '../components/ui/ScrollableTable';

const CONSOLE_VIEWS = ['queue', 'all', 'fairness', 'audit', 'model'] as const;
type ConsoleView = (typeof CONSOLE_VIEWS)[number];
type SortOrder = 'newest' | 'oldest' | 'scoreHigh' | 'scoreLow';

export default function ConsolePage() {
  const { t } = useTranslation();
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const apiKeyInputId = useId();
  const viewSelectId = useId();
  const searchInputId = useId();
  const statusFilterId = useId();
  const sortSelectId = useId();

  // Kept strictly in memory (never localStorage or sessionStorage).
  const [apiKey, setApiKey] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rawJsonOpen, setRawJsonOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | CredPathStatus>('all');
  const [sortOrder, setSortOrder] = useState<SortOrder>('newest');

  const tabParam = searchParams.get('tab');
  const activeView: ConsoleView =
    pathname === '/fairness'
      ? 'fairness'
      : CONSOLE_VIEWS.includes(tabParam as ConsoleView)
        ? (tabParam as ConsoleView)
        : 'all';

  const selectView = (view: ConsoleView) => {
    const next = new URLSearchParams(search);
    if (view === 'all') {
      next.delete('tab');
    } else {
      next.set('tab', view);
    }
    if (pathname === '/fairness') {
      const nextSearch = next.toString();
      navigate(nextSearch ? `/console?${nextSearch}` : '/console', { replace: true });
      return;
    }
    setSearchParams(next, { replace: true });
  };

  const rawJsonButtonRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);

  const decisionsQuery = useQuery({
    queryKey: ['console', 'decisions', apiKey],
    queryFn: () => credPathApi.listDecisions(apiKey),
  });

  const activeDecisionId =
    selectedId ?? (activeView === 'model' ? (decisionsQuery.data?.[0]?.id ?? null) : null);

  const detailQuery = useQuery({
    queryKey: ['console', 'decision', activeDecisionId, apiKey],
    queryFn: () => credPathApi.getDecision(activeDecisionId!, apiKey),
    enabled: Boolean(activeDecisionId),
  });

  const fairnessQuery = useQuery({
    queryKey: ['console', 'fairness', apiKey],
    queryFn: () => credPathApi.getFairness(apiKey),
  });

  const auditMutation = useMutation({
    mutationFn: () => credPathApi.verifyAudit(apiKey),
  });

  useEffect(() => {
    if (!rawJsonOpen) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setRawJsonOpen(false);
        rawJsonButtonRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [rawJsonOpen]);

  const visibleDecisions = useMemo(() => {
    const queryText = searchTerm.trim().toLowerCase();
    const filtered = (decisionsQuery.data ?? []).filter((item) => {
      if (activeView === 'queue' && !(item.review_requested || item.status === 'review')) {
        return false;
      }
      if (statusFilter !== 'all' && item.status !== statusFilter) {
        return false;
      }
      if (queryText && !item.id.toLowerCase().includes(queryText)) {
        return false;
      }
      return true;
    });

    return [...filtered].sort((a, b) => {
      switch (sortOrder) {
        case 'oldest':
          return a.created_at.localeCompare(b.created_at);
        case 'scoreHigh':
          return b.score - a.score;
        case 'scoreLow':
          return a.score - b.score;
        case 'newest':
        default:
          return b.created_at.localeCompare(a.created_at);
      }
    });
  }, [decisionsQuery.data, activeView, statusFilter, searchTerm, sortOrder]);

  const detail = detailQuery.data;

  return (
    <article className="mx-auto max-w-[var(--cp-container-max)] space-y-8 py-8 sm:py-12">
      <header className="space-y-2">
        <p className="text-sm font-semibold uppercase tracking-wide text-brand">
          {t('console.eyebrow')}
        </p>
        <h1 className="text-3xl font-semibold tracking-tight text-ink">{t('console.title')}</h1>
        <p className="max-w-2xl text-base text-ink-muted">{t('console.intro')}</p>
      </header>

      {/* API Key (in-memory only) & View selector */}
      <section
        aria-label={t('console.controlsLabel')}
        className="grid gap-4 rounded-card border border-line bg-surface p-4 shadow-card md:grid-cols-2"
      >
        <div>
          <label htmlFor={apiKeyInputId} className="block text-sm font-semibold text-ink">
            {t('console.apiKey.label')}
          </label>
          <input
            id={apiKeyInputId}
            type="password"
            autoComplete="off"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            aria-describedby={`${apiKeyInputId}-help`}
            className="mt-1.5 block min-h-11 w-full rounded-md border border-line-strong bg-canvas px-3 py-2 text-sm text-ink"
          />
          <p id={`${apiKeyInputId}-help`} className="mt-1 text-xs text-ink-subtle">
            {t('console.apiKey.help')}
          </p>
        </div>

        <div>
          <label htmlFor={viewSelectId} className="block text-sm font-semibold text-ink">
            {t('console.view.label')}
          </label>
          <select
            id={viewSelectId}
            value={activeView}
            onChange={(e) => selectView(e.target.value as ConsoleView)}
            className="mt-1.5 block min-h-11 w-full rounded-md border border-line-strong bg-canvas px-3 py-2 text-sm text-ink"
          >
            {CONSOLE_VIEWS.map((view) => (
              <option key={view} value={view}>
                {t(`console.tabs.${view}`)}
              </option>
            ))}
          </select>
        </div>
      </section>

      {activeView === 'queue' || activeView === 'all' ? (
        <>
          {/* Decisions Table */}
          <section
            id="console-decisions"
            aria-labelledby="decisions-heading"
            className="space-y-3 scroll-mt-24"
          >
            <h2 id="decisions-heading" className="text-xl font-semibold text-ink">
              {activeView === 'queue' ? t('console.tabs.queue') : t('console.decisions.title')}
            </h2>

            <div className="grid gap-3 rounded-md border border-line bg-surface p-3 sm:grid-cols-3">
              <div>
                <label htmlFor={searchInputId} className="block text-xs font-semibold text-ink">
                  {t('console.decisions.searchLabel')}
                </label>
                <input
                  id={searchInputId}
                  type="search"
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  placeholder={t('console.decisions.searchPlaceholder')}
                  className="mt-1 block min-h-11 w-full rounded-md border border-line-strong bg-canvas px-3 py-1.5 text-sm text-ink"
                />
              </div>
              <div>
                <label htmlFor={statusFilterId} className="block text-xs font-semibold text-ink">
                  {t('console.decisions.statusFilterLabel')}
                </label>
                <select
                  id={statusFilterId}
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value as 'all' | CredPathStatus)}
                  className="mt-1 block min-h-11 w-full rounded-md border border-line-strong bg-canvas px-3 py-1.5 text-sm text-ink"
                >
                  <option value="all">{t('console.filter.all')}</option>
                  {CREDPATH_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {t(`status.${status}.label`)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor={sortSelectId} className="block text-xs font-semibold text-ink">
                  {t('console.decisions.sortLabel')}
                </label>
                <select
                  id={sortSelectId}
                  value={sortOrder}
                  onChange={(e) => setSortOrder(e.target.value as SortOrder)}
                  className="mt-1 block min-h-11 w-full rounded-md border border-line-strong bg-canvas px-3 py-1.5 text-sm text-ink"
                >
                  <option value="newest">{t('console.decisions.sort.newest')}</option>
                  <option value="oldest">{t('console.decisions.sort.oldest')}</option>
                  <option value="scoreHigh">{t('console.decisions.sort.scoreHigh')}</option>
                  <option value="scoreLow">{t('console.decisions.sort.scoreLow')}</option>
                </select>
              </div>
            </div>

            {decisionsQuery.isLoading ? (
              <p className="text-sm text-ink-muted">{t('common.loading')}</p>
            ) : decisionsQuery.isError ? (
              <div role="alert" className="space-y-2 rounded-md border border-line bg-surface p-4">
                <p className="text-sm text-status-rejected-no-path-fg">
                  {t('console.decisions.error')}
                </p>
                <button
                  type="button"
                  onClick={() => {
                    void decisionsQuery.refetch();
                  }}
                  className="inline-flex min-h-11 items-center rounded-md border border-line-strong px-4 py-2 text-sm font-semibold text-ink"
                >
                  {t('common.retry')}
                </button>
              </div>
            ) : visibleDecisions.length === 0 ? (
              <p className="rounded-md border border-line bg-surface p-4 text-sm text-ink-muted">
                {t('console.decisions.empty')}
              </p>
            ) : (
              <ScrollableTable ariaLabel={t('console.decisions.tableLabel')}>
                <table className="w-full min-w-[36rem] border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-line bg-canvas text-xs font-semibold uppercase tracking-wide text-ink-muted">
                      <th scope="col" className="px-4 py-3">
                        {t('console.decisions.colId')}
                      </th>
                      <th scope="col" className="px-4 py-3">
                        {t('console.decisions.colStatus')}
                      </th>
                      <th scope="col" className="px-4 py-3">
                        {t('console.decisions.colScore')}
                      </th>
                      <th scope="col" className="px-4 py-3">
                        {t('console.decisions.colAction')}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleDecisions.map((item) => (
                      <tr key={item.id} className="border-b border-line last:border-b-0">
                        <th scope="row" className="px-4 py-3 font-mono text-xs text-ink">
                          {item.id}
                        </th>
                        <td className="px-4 py-3">
                          <StatusBadge status={item.status} />
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-ink-muted">
                          {Math.round(item.score * 100)}%
                        </td>
                        <td className="px-4 py-3">
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedId(item.id);
                              setRawJsonOpen(false);
                            }}
                            className="inline-flex min-h-11 items-center rounded-md border border-line-strong bg-canvas px-3 py-1.5 text-xs font-semibold text-ink hover:bg-surface"
                          >
                            {t('console.decisions.inspect')}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ScrollableTable>
            )}
          </section>

          {/* Decision Detail: SHAP vs LIME + Model Info + Raw JSON Drawer */}
          {selectedId ? (
            <section
              aria-labelledby="detail-heading"
              className="space-y-4 rounded-card border border-line bg-surface p-5 shadow-card"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 id="detail-heading" className="text-xl font-semibold text-ink">
                  {t('console.detail.title', { id: selectedId })}
                </h2>
                <button
                  ref={rawJsonButtonRef}
                  type="button"
                  aria-expanded={rawJsonOpen}
                  onClick={() => setRawJsonOpen((prev) => !prev)}
                  className="inline-flex min-h-11 items-center rounded-md border border-line-strong bg-canvas px-4 py-2 text-sm font-semibold text-ink hover:bg-surface"
                >
                  {rawJsonOpen ? t('console.detail.hideJson') : t('console.detail.showJson')}
                </button>
              </div>

              {detailQuery.isLoading ? (
                <p className="text-sm text-ink-muted">{t('common.loading')}</p>
              ) : detail?.lender_detail ? (
                <div className="space-y-4">
                  <dl className="grid gap-3 rounded-md border border-line bg-canvas p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
                    <div>
                      <dt className="text-xs font-semibold uppercase text-ink-subtle">
                        {t('console.detail.modelVersion')}
                      </dt>
                      <dd className="mt-0.5 font-mono text-ink">
                        {detail.lender_detail.model_version}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-semibold uppercase text-ink-subtle">
                        {t('console.detail.bundleHash')}
                      </dt>
                      <dd className="mt-0.5 truncate font-mono text-ink">
                        {detail.lender_detail.bundle_hash}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-semibold uppercase text-ink-subtle">
                        {t('console.detail.agreement')}
                      </dt>
                      <dd className="mt-0.5 font-mono text-ink">
                        {Math.round(detail.lender_detail.shap_lime_agreement * 100)}%
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-semibold uppercase text-ink-subtle">
                        {t('console.detail.reliability')}
                      </dt>
                      <dd className="mt-0.5 font-mono text-ink">
                        {Math.round(detail.lender_detail.reliability_score * 100)}%
                      </dd>
                    </div>
                  </dl>

                  {/* Side-by-side SHAP vs LIME on md+, stacked on 360px */}
                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="rounded-md border border-line bg-canvas p-4">
                      <h3 className="text-base font-semibold text-ink">
                        {t('console.detail.shapTitle')}
                      </h3>
                      <ul className="mt-2 space-y-1.5 text-sm">
                        {detail.lender_detail.attributions.map((attr) => (
                          <li key={`shap-${attr.feature}`} className="flex justify-between gap-2">
                            <span className="text-ink">{t(attr.label_key)}</span>
                            <span className="font-mono text-xs text-ink-muted">
                              {attr.shap_value.toFixed(3)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <div className="rounded-md border border-line bg-canvas p-4">
                      <h3 className="text-base font-semibold text-ink">
                        {t('console.detail.limeTitle')}
                      </h3>
                      <ul className="mt-2 space-y-1.5 text-sm">
                        {detail.lender_detail.attributions.map((attr) => (
                          <li key={`lime-${attr.feature}`} className="flex justify-between gap-2">
                            <span className="text-ink">{t(attr.label_key)}</span>
                            <span className="font-mono text-xs text-ink-muted">
                              {attr.lime_value.toFixed(3)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {rawJsonOpen ? (
                    <div
                      ref={drawerRef}
                      role="region"
                      aria-label={t('console.detail.rawJsonLabel')}
                      className="rounded-md border border-line-strong bg-canvas p-4"
                    >
                      <pre className="max-h-80 overflow-auto font-mono text-xs text-ink">
                        {JSON.stringify(detail, null, 2)}
                      </pre>
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="text-sm text-ink-muted">{t('console.detail.unavailable')}</p>
              )}
            </section>
          ) : null}
        </>
      ) : null}

      {activeView === 'audit' ? (
        <section
          id="console-audit"
          aria-labelledby="audit-heading"
          className="space-y-3 rounded-card border border-line bg-surface p-5 shadow-card scroll-mt-24"
        >
          <h2 id="audit-heading" className="text-xl font-semibold text-ink">
            {t('console.audit.title')}
          </h2>
          <p className="text-sm text-ink-muted">{t('console.audit.subtitle')}</p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={auditMutation.isPending}
              onClick={() => auditMutation.mutate()}
              className="inline-flex min-h-11 items-center rounded-md bg-brand px-4 py-2 text-sm font-semibold text-on-brand hover:bg-brand-strong disabled:opacity-60"
            >
              {auditMutation.isPending
                ? t('console.audit.running')
                : auditMutation.data
                  ? t('console.audit.replay')
                  : t('console.audit.verify')}
            </button>
          </div>
          {auditMutation.isError ? (
            <div
              role="alert"
              className="space-y-2 rounded-md border border-status-rejected-no-path-border bg-status-rejected-no-path-bg p-3 text-sm text-status-rejected-no-path-fg"
            >
              <p className="font-medium">{t('console.audit.error')}</p>
              <button
                type="button"
                onClick={() => auditMutation.mutate()}
                className="inline-flex min-h-11 items-center rounded-md border border-status-rejected-no-path-border bg-surface px-4 py-2 text-sm font-semibold text-ink"
              >
                {t('common.retry')}
              </button>
            </div>
          ) : null}
          {auditMutation.data ? (
            <div
              role="status"
              className={`rounded-md border p-3 text-sm ${
                auditMutation.data.valid
                  ? 'border-status-approved-border bg-status-approved-bg text-status-approved-fg'
                  : 'border-status-rejected-no-path-border bg-status-rejected-no-path-bg text-status-rejected-no-path-fg'
              }`}
            >
              <p className="font-semibold">
                {auditMutation.data.valid ? t('console.audit.valid') : t('console.audit.invalid')}
              </p>
              <p className="mt-1 text-xs">
                {t('console.audit.checkedCount', { count: auditMutation.data.checked_entries })}
              </p>
              <p className="mt-1 font-mono text-xs">
                {t('console.audit.lastHash', { hash: auditMutation.data.last_hash })}
              </p>
              <p className="mt-0.5 font-mono text-xs">
                {t('console.audit.verifiedAt', { timestamp: auditMutation.data.verified_at })}
              </p>
            </div>
          ) : null}
        </section>
      ) : null}

      {activeView === 'fairness' ? (
        <section
          id="console-fairness"
          aria-labelledby="fairness-heading"
          className="space-y-3 rounded-card border border-line bg-surface p-5 shadow-card scroll-mt-24"
        >
          <h2 id="fairness-heading" className="text-xl font-semibold text-ink">
            {t('console.fairness.title')}
          </h2>
          {fairnessQuery.isLoading ? (
            <p className="text-sm text-ink-muted">{t('common.loading')}</p>
          ) : fairnessQuery.isError ? (
            <div role="alert" className="space-y-2 rounded-md border border-line bg-canvas p-4">
              <p className="text-sm text-status-rejected-no-path-fg">
                {t('console.fairness.error')}
              </p>
              <button
                type="button"
                onClick={() => {
                  void fairnessQuery.refetch();
                }}
                className="inline-flex min-h-11 items-center rounded-md border border-line-strong bg-surface px-4 py-2 text-sm font-semibold text-ink"
              >
                {t('common.retry')}
              </button>
            </div>
          ) : fairnessQuery.data ? (
            <div className="space-y-3">
              <p className="inline-flex rounded-pill border border-line bg-canvas px-3 py-1 font-mono text-xs font-semibold text-ink">
                {t('console.fairness.parityGap', {
                  attribute: t(fairnessQuery.data.attribute_key),
                  gap: Math.round(fairnessQuery.data.parity_gap * 100),
                })}
              </p>
              <ScrollableTable ariaLabel={t('console.fairness.tableLabel')}>
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-line bg-canvas text-xs font-semibold uppercase text-ink-muted">
                    <th scope="col" className="px-3 py-2">
                      {t('console.fairness.colGroup')}
                    </th>
                    <th scope="col" className="px-3 py-2">
                      {t('console.fairness.colApproval')}
                    </th>
                    <th scope="col" className="px-3 py-2">
                      {t('console.fairness.colRecourse')}
                    </th>
                    <th scope="col" className="px-3 py-2">
                      {t('console.fairness.colN')}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {fairnessQuery.data.groups.map((group) => (
                    <tr key={group.group_key} className="border-b border-line last:border-b-0">
                      <th scope="row" className="px-3 py-2 font-medium text-ink">
                        {t(group.group_key)}
                      </th>
                      <td className="px-3 py-2 font-mono text-xs text-ink-muted">
                        {Math.round(group.approval_rate * 100)}%
                      </td>
                      <td className="px-3 py-2 font-mono text-xs text-ink-muted">
                        {Math.round(group.recourse_rate * 100)}%
                      </td>
                      <td className="px-3 py-2 font-mono text-xs text-ink-muted">
                        {group.sample_size}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollableTable>
            </div>
          ) : (
            <p className="text-sm text-ink-muted">{t('console.fairness.unavailable')}</p>
          )}
        </section>
      ) : null}

      {activeView === 'model' ? (
        <section
          id="console-model"
          aria-labelledby="console-model-heading"
          className="scroll-mt-24 space-y-3 rounded-card border border-line bg-surface p-5 shadow-card"
        >
          <h2 id="console-model-heading" className="text-xl font-semibold text-ink">
            {t('console.model.title')}
          </h2>
          <p className="text-sm text-ink-muted">{t('console.model.body')}</p>
          {decisionsQuery.isLoading || detailQuery.isLoading ? (
            <p className="text-sm text-ink-muted">{t('common.loading')}</p>
          ) : decisionsQuery.isError || detailQuery.isError ? (
            <div role="alert" className="space-y-2 rounded-md border border-line bg-canvas p-4">
              <p className="text-sm text-status-rejected-no-path-fg">
                {t('console.model.error')}
              </p>
              <button
                type="button"
                onClick={() => {
                  void decisionsQuery.refetch();
                  if (activeDecisionId) {
                    void detailQuery.refetch();
                  }
                }}
                className="inline-flex min-h-11 items-center rounded-md border border-line-strong bg-surface px-4 py-2 text-sm font-semibold text-ink"
              >
                {t('common.retry')}
              </button>
            </div>
          ) : detail?.lender_detail ? (
            <dl className="grid gap-3 rounded-control bg-canvas p-4 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-xs font-semibold uppercase text-ink-subtle">
                  {t('console.detail.modelVersion')}
                </dt>
                <dd className="mt-0.5 font-mono text-ink">{detail.lender_detail.model_version}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase text-ink-subtle">
                  {t('console.detail.bundleHash')}
                </dt>
                <dd className="mt-0.5 truncate font-mono text-ink">
                  {detail.lender_detail.bundle_hash}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase text-ink-subtle">
                  {t('console.detail.policyVersion')}
                </dt>
                <dd className="mt-0.5 font-mono text-ink">
                  {detail.lender_detail.policy_version}
                </dd>
              </div>
            </dl>
          ) : (
            <p className="text-sm text-ink-muted">{t('console.model.unavailable')}</p>
          )}
        </section>
      ) : null}
    </article>
  );
}
