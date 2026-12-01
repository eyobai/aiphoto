import { QueryClient } from '@tanstack/react-query';
import { ApiError } from './api/errors';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // The API client already retried safe requests; only retry once more on a dropped connection.
      retry: (count, error) => count < 1 && error instanceof ApiError && error.code === 'NETWORK_ERROR',
      refetchOnWindowFocus: false,
    },
  },
});
