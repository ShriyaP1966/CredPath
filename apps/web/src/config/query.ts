import { QueryClient } from '@tanstack/react-query';

/** One retry keeps transient demo-network blips recoverable without hiding errors. */
const RETRY_COUNT = 1;
/** Decisions only change when a new bundle is loaded; avoid needless refetches. */
const STALE_TIME_MS = 30_000;

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: RETRY_COUNT,
      staleTime: STALE_TIME_MS,
      refetchOnWindowFocus: false,
    },
  },
});
