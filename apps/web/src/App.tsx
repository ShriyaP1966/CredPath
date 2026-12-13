import { lazy, Suspense } from 'react';
import { Route, Routes } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Shell } from './components/layout/Shell';
import { HomePage } from './pages/HomePage';
import { NotFoundPage } from './pages/NotFoundPage';

const DemoPage = lazy(() => import('./pages/DemoPage'));
const CheckPage = lazy(() => import('./pages/CheckPage'));
const ReportPage = lazy(() => import('./pages/ReportPage'));
const ConsolePage = lazy(() => import('./pages/ConsolePage'));
const EvidencePage = lazy(() => import('./pages/EvidencePage'));
const MethodologyPage = lazy(() => import('./pages/MethodologyPage'));
const ModelCardPage = lazy(() => import('./pages/ModelCardPage'));
const PrivacyThreatPage = lazy(() => import('./pages/PrivacyThreatPage'));

function RouteLoadingFallback() {
  const { t } = useTranslation();
  return (
    <div className="mx-auto max-w-[var(--cp-layout-max)] py-10">
      <p className="text-base text-ink-muted">{t('common.loading')}</p>
    </div>
  );
}

export function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<HomePage />} />
        <Route
          path="/demo"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <DemoPage />
            </Suspense>
          }
        />
        <Route
          path="/check"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <CheckPage />
            </Suspense>
          }
        />
        {/* The API keeps no decision records, so a report has no server id. The report is held in
            memory by the last check; /report/:id is an old link shape and shows the same
            "start a new check" message when nothing is held. */}
        <Route
          path="/report"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <ReportPage />
            </Suspense>
          }
        />
        <Route
          path="/report/:id"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <ReportPage />
            </Suspense>
          }
        />
        <Route
          path="/fairness"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <ConsolePage />
            </Suspense>
          }
        />
        <Route
          path="/console"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <ConsolePage />
            </Suspense>
          }
        />
        <Route
          path="/evidence"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <EvidencePage />
            </Suspense>
          }
        />
        <Route
          path="/methodology"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <MethodologyPage />
            </Suspense>
          }
        />
        <Route
          path="/model-card"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <ModelCardPage />
            </Suspense>
          }
        />
        <Route
          path="/privacy"
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <PrivacyThreatPage />
            </Suspense>
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
