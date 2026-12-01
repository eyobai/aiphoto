import { useQuery } from '@tanstack/react-query';
import { api, unwrap } from './client';

export const meKey = ['me'] as const;

/** The account: plan (free = watermark) and credit balance. */
export function useMe() {
  return useQuery({ queryKey: meKey, queryFn: () => unwrap(api.GET('/api/v1/me')) });
}

export function useScenePresets() {
  return useQuery({
    queryKey: ['scene-presets'],
    queryFn: () => unwrap(api.GET('/api/v1/scene-presets')),
    staleTime: 3_600_000,
  });
}
