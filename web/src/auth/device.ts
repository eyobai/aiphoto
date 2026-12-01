import { config } from '../config';
import { language } from '../i18n/i18n';

const STORAGE_KEY = 'aiphoto.device';

/**
 * The anonymous account of this browser. There is no sign-in in the MVP: the first API call creates an account
 * and the token is kept in local storage. A phone number can be attached to the account later.
 */
let cached: string | null = null;
let pending: Promise<string> | null = null;

function read(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null; // storage blocked (private mode): the account lasts for this visit only
  }
}

function write(token: string): void {
  try {
    localStorage.setItem(STORAGE_KEY, token);
  } catch {
    // Not remembered on this device.
  }
}

async function register(): Promise<string> {
  const response = await fetch(`${config.apiBaseUrl}/api/v1/devices`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ platform: 'web', locale: language.get() }),
  }).catch(() => {
    throw new Error('network');
  });
  if (!response.ok) throw new Error(`device registration failed: ${response.status}`);
  const body = (await response.json()) as { token: string };
  write(body.token);
  return body.token;
}

export const device = {
  /** The token, registering this browser once if needed (concurrent callers share one registration). */
  async token(): Promise<string> {
    cached ??= read();
    if (cached) return cached;
    pending ??= register().finally(() => {
      pending = null;
    });
    cached = await pending;
    return cached;
  },
  /** For tests. */
  reset(): void {
    cached = null;
    pending = null;
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
  },
};
