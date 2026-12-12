import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import type { ReactElement } from 'react';
import { App } from '../App';

/** Render the real app (router + shell) with a disposable query cache. */
export function renderApp(initialEntries: string[] = ['/']) {
  const testQueryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  const ui: ReactElement = <App />;

  return render(
    <QueryClientProvider client={testQueryClient}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}
