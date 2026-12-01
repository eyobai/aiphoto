export const config = {
  appName: 'AI Photo',
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, ''),
  /** Longest side of photos we process: enough for 1080-2000 px exports, small enough for cheap phones. */
  maxPhotoSide: 1600,
  /** Credits one AI scene costs (the server is the authority; this is for labels). */
  creditsPerScene: 1,
} as const;
