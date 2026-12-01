import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { loadEnv, type Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

/**
 * Content-Security-Policy for the built page. The device token is kept in browser storage, so the page must never
 * run a script it did not ship with. Images may come from the API's storage (presigned URLs) and from blobs the
 * editor creates. Not applied by the dev server, whose hot reload needs inline scripts.
 */
function contentSecurityPolicy(apiBaseUrl: string, storageOrigin: string): Plugin {
  const api = apiBaseUrl.startsWith('/') ? '' : new URL(apiBaseUrl).origin;
  const policy = [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "font-src 'self'",
    `img-src 'self' blob: data: ${storageOrigin}`.trim(),
    // The finished video ad plays straight from storage.
    `media-src 'self' blob: ${storageOrigin}`.trim(),
    `connect-src 'self' ${api} ${storageOrigin}`.trim(),
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join('; ');
  return {
    name: 'content-security-policy',
    apply: 'build',
    transformIndexHtml: (html) =>
      html.replace('<head>', `<head>\n    <meta http-equiv="Content-Security-Policy" content="${policy}" />`),
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const target = process.env.API_PROXY_TARGET;
  const proxy = target ? { '/api': { target, changeOrigin: true } } : undefined;
  return {
    plugins: [
      react(),
      tailwindcss(),
      contentSecurityPolicy(env.VITE_API_BASE_URL || 'http://localhost:8000', env.VITE_STORAGE_ORIGIN || ''),
    ],
    build: {
      rolldownOptions: {
        output: { advancedChunks: { groups: [{ name: 'vendor', test: /node_modules/ }] } },
      },
    },
    server: { port: 5173, strictPort: true, proxy },
    preview: { port: 5173, strictPort: true, proxy },
    test: {
      environment: 'jsdom',
      setupFiles: ['src/test/setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
      restoreMocks: true,
    },
  };
});
