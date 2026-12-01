import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { device } from '../auth/device';
import { ApiError, errorMessage } from './errors';
import { fetchWithRetry, isSafeToRepeat } from './retry';
import { uploadImage, waitForJob } from './transfer';
import type { Job, UploadTicket } from './client';

const noSleep = { sleep: async () => {} };
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('fetchWithRetry', () => {
  it('retries safe requests on network errors and 503, then succeeds', async () => {
    const fetcher = vi
      .fn<(r: Request) => Promise<Response>>()
      .mockRejectedValueOnce(new TypeError('offline'))
      .mockResolvedValueOnce(new Response('', { status: 503 }))
      .mockResolvedValueOnce(new Response('ok'));
    const r = await fetchWithRetry(new Request('http://x/a'), fetcher, noSleep);
    expect(await r.text()).toBe('ok');
    expect(fetcher).toHaveBeenCalledTimes(3);
  });

  it('resends the same body on a retried POST with an Idempotency-Key', async () => {
    const bodies: string[] = [];
    const fetcher = vi.fn(async (r: Request) => {
      bodies.push(await r.text());
      if (bodies.length === 1) throw new TypeError('offline');
      return new Response('ok');
    });
    const req = new Request('http://x/a', {
      method: 'POST',
      body: '{"a":1}',
      headers: { 'Idempotency-Key': 'k' },
    });
    await fetchWithRetry(req, fetcher, noSleep);
    expect(bodies).toEqual(['{"a":1}', '{"a":1}']);
  });

  it('never repeats a POST without an Idempotency-Key', async () => {
    const fetcher = vi.fn().mockRejectedValue(new TypeError('offline'));
    await expect(
      fetchWithRetry(new Request('http://x', { method: 'POST' }), fetcher, noSleep),
    ).rejects.toThrow();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(isSafeToRepeat(new Request('http://x', { method: 'PUT' }))).toBe(true);
  });

  it('gives up after the retry budget', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response('', { status: 502 }));
    const r = await fetchWithRetry(new Request('http://x'), fetcher, { ...noSleep, retries: 2 });
    expect(r.status).toBe(502);
    expect(fetcher).toHaveBeenCalledTimes(3);
  });
});

describe('errors', () => {
  it('maps API responses to stable codes and seller wording', () => {
    expect(ApiError.fromResponse(402, { detail: { code: 'insufficient_credits', balance: 0 } }).code).toBe(
      'insufficient_credits',
    );
    expect(ApiError.fromResponse(429, { detail: 'too many' }).code).toBe('rate_limited');
    expect(errorMessage(ApiError.job('content_rejected'))).toMatch(/refunded/);
    expect(errorMessage(new Error('boom'))).toMatch(/Something went wrong/);
  });
});

describe('upload and jobs (against a fake API)', () => {
  let calls: string[];
  beforeEach(() => {
    calls = [];
    device.reset();
    localStorage.setItem('aiphoto.device', 'dev_test');
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request) => {
        const url = new URL(input.url);
        calls.push(`${input.method} ${url.pathname}`);
        expect(input.headers.get('Authorization')).toBe('Bearer dev_test');
        if (url.pathname.endsWith('/uploads')) return json(201, ticket('a1', 'u1'));
        if (url.pathname.endsWith('/url')) return json(200, ticket('a1', 'u2'));
        if (url.pathname.endsWith('/complete')) return json(200, { asset_id: 'a1', status: 'ready' });
        if (url.pathname.includes('/jobs/')) return json(200, nextJob());
        return json(404, {});
      }),
    );
  });
  afterEach(() => vi.unstubAllGlobals());

  const ticket = (asset_id: string, url: string): UploadTicket => ({
    asset_id,
    upload_url: `http://s3/${url}`,
    headers: { 'Content-Type': 'image/jpeg' },
  });
  let jobs: Job[] = [];
  const nextJob = () => jobs.shift()!;

  it('retries a dropped PUT, renews an expired URL, then completes', async () => {
    const put = vi
      .fn()
      .mockRejectedValueOnce(ApiError.network())
      .mockResolvedValueOnce(403)
      .mockResolvedValueOnce(200);
    const id = await uploadImage(new Blob(['x'], { type: 'image/jpeg' }), 'original', undefined, {
      put,
      ...noSleep,
    });
    expect(id).toBe('a1');
    expect(put.mock.calls.map((c) => (c[0] as UploadTicket).upload_url)).toEqual([
      'http://s3/u1',
      'http://s3/u1',
      'http://s3/u2',
    ]);
    expect(calls).toEqual([
      'POST /api/v1/uploads',
      'POST /api/v1/uploads/a1/url',
      'POST /api/v1/uploads/a1/complete',
    ]);
  });

  it('polls a job until it succeeds', async () => {
    const base = { job_id: 'j', type: 'scene', error: null, result: null, progress: 0 };
    jobs = [
      { ...base, status: 'running' },
      { ...base, status: 'succeeded', result: { url: 'u' } },
    ];
    const done = await waitForJob({ ...base, status: 'queued' }, noSleep);
    expect(done.result).toEqual({ url: 'u' });
  });

  it('turns a failed job into its error code', async () => {
    const base = { job_id: 'j', type: 'scene', result: null, progress: 0 };
    jobs = [{ ...base, status: 'failed', error: 'content_rejected' }];
    await expect(waitForJob({ ...base, status: 'queued', error: null }, noSleep)).rejects.toMatchObject({
      code: 'content_rejected',
    });
  });
});
