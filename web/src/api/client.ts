import createClient from 'openapi-fetch';
import { device } from '../auth/device';
import { config } from '../config';
import { ApiError } from './errors';
import { fetchWithRetry } from './retry';
import type { components, paths } from './schema';

export type Me = components['schemas']['MeOut'];
export type Job = components['schemas']['JobOut'];
export type ScenePreset = components['schemas']['PresetOut'];
export type UploadTicket = components['schemas']['UploadOut'];
export type Asset = components['schemas']['AssetOut'];

async function send(request: Request): Promise<Response> {
  try {
    return await fetch(request);
  } catch {
    throw ApiError.network();
  }
}

/** Every call carries the device token (creating the anonymous account on first use) and is retried if safe. */
async function apiFetch(request: Request): Promise<Response> {
  const url = new URL(request.url);
  if (!url.pathname.endsWith('/devices')) {
    request.headers.set('Authorization', `Bearer ${await device.token()}`);
  }
  return fetchWithRetry(request, send);
}

export const api = createClient<paths>({ baseUrl: config.apiBaseUrl, fetch: apiFetch });

/** The data of an openapi-fetch result, or the error as an {@link ApiError}. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<NonNullable<T>> {
  const { data, error, response } = await call;
  if (error !== undefined || data === undefined || data === null) {
    throw ApiError.fromResponse(response.status, error ?? null);
  }
  return data as NonNullable<T>;
}

export const newIdempotencyKey = (): string => crypto.randomUUID();
