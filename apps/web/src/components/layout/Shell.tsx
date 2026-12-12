import { Outlet } from 'react-router-dom';
import { SkipLink } from './SkipLink';
import { TopBar } from './TopBar';
import { DisclaimerFooter } from './DisclaimerFooter';
import { DraftTranslationBanner } from './DraftTranslationBanner';
import { useDocumentTitle } from '../../hooks/useDocumentTitle';

export function Shell() {
  useDocumentTitle();

  return (
    <div className="flex min-h-dvh flex-col bg-canvas">
      <SkipLink />
      <TopBar />
      <main
        id="main-content"
        tabIndex={-1}
        className="flex-1 px-[var(--cp-space-gutter)] pb-16 focus-visible:outline-offset-[-4px]"
      >
        <DraftTranslationBanner />
        <Outlet />
      </main>
      <DisclaimerFooter />
    </div>
  );
}
