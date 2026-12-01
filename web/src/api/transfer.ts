import { api, newIdempotencyKey, unwrap, type Job, type UploadTicket } from './client';
import { ApiError } from './errors';
import { backoffMs } from './retry';

/**
 * PUT bytes to a presigned storage URL with upload progress (fetch cannot report upload progress, XHR can).
 * Resolves with the HTTP status; rejects only when the network fails.
 */
export function putWithProgress(
  ticket: UploadTicket,
  body: Blob,
  onProgress?: (fraction: number) => void,
): Promise<number> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', ticket.upload_url);
    for (const [k, v] of Object.entries(ticket.headers)) xhr.setRequestHeader(k, v);
    if (onProgress) xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => resolve(xhr.status);
    xhr.onerror = () => reject(ApiError.network());
    xhr.ontimeout = () => reject(ApiError.network());
    xhr.timeout = 120_000;
    xhr.send(body);
  });
}

export interface UploadDeps {
  put?: typeof putWithProgress;
  sleep?: (ms: number) => Promise<void>;
  retries?: number;
}

/**
 * Upload a file in three steps that can each be repeated: ticket -> PUT to storage -> complete. The PUT is retried
 * with backoff on a dropped connection; if the presigned URL expired meanwhile (403), a new one is requested.
 */
export async function uploadImage(
  blob: Blob,
  kind: 'original' | 'logo',
  onProgress?: (fraction: number) => void,
  {
    put = putWithProgress,
    sleep = (ms) => new Promise((r) => setTimeout(r, ms)),
    retries = 4,
  }: UploadDeps = {},
): Promise<string> {
  const contentType = blob.type as 'image/jpeg' | 'image/png' | 'image/webp';
  let ticket = await unwrap(
    api.POST('/api/v1/uploads', { body: { kind, content_type: contentType, size_bytes: blob.size } }),
  );
  let renewed = false;
  for (let attempt = 0; ; attempt++) {
    let status: number | null = null;
    try {
      status = await put(ticket, blob, onProgress);
    } catch (e) {
      if (attempt >= retries) throw e;
    }
    if (status !== null && status >= 200 && status < 300) break;
    if (status === 403 && !renewed) {
      renewed = true;
      ticket = await unwrap(
        api.POST('/api/v1/uploads/{asset_id}/url', { params: { path: { asset_id: ticket.asset_id } } }),
      );
      continue;
    }
    if (status !== null && status < 500) throw new ApiError(status, `HTTP_${status}`, 'upload refused');
    if (attempt >= retries) throw ApiError.network();
    await sleep(backoffMs(attempt, 1000, Math.random));
  }
  await unwrap(
    api.POST('/api/v1/uploads/{asset_id}/complete', { params: { path: { asset_id: ticket.asset_id } } }),
  );
  return ticket.asset_id;
}

/** Poll a job until it finishes: fast at first (jobs often take a few seconds), then every few seconds. */
export async function waitForJob(
  job: Job,
  {
    timeoutMs = 180_000,
    sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms)),
    onUpdate,
  }: { timeoutMs?: number; sleep?: (ms: number) => Promise<void>; onUpdate?: (j: Job) => void } = {},
): Promise<Job> {
  const deadline = Date.now() + timeoutMs;
  let current = job;
  let delay = 800;
  while (current.status !== 'succeeded' && current.status !== 'failed') {
    if (Date.now() > deadline) throw ApiError.job('timeout');
    await sleep(delay);
    try {
      current = await unwrap(
        api.GET('/api/v1/jobs/{job_id}', { params: { path: { job_id: current.job_id } } }),
      );
      onUpdate?.(current);
    } catch (e) {
      // Keep polling through short outages; the deadline still applies.
      if (!(e instanceof ApiError && e.code === 'NETWORK_ERROR')) throw e;
    }
    delay = Math.min(4000, Math.round(delay * 1.5));
  }
  if (current.status === 'failed') throw ApiError.job(current.error ?? 'failed');
  return current;
}

/** Download a result image (presigned URL) as a Blob, retrying a dropped connection. */
export async function downloadBlob(url: string, retries = 3): Promise<Blob> {
  for (let attempt = 0; ; attempt++) {
    try {
      const r = await fetch(url);
      if (r.ok) return await r.blob();
      if (r.status < 500 || attempt >= retries)
        throw new ApiError(r.status, `HTTP_${r.status}`, 'download failed');
    } catch (e) {
      if (e instanceof ApiError || attempt >= retries) throw e instanceof ApiError ? e : ApiError.network();
    }
    await new Promise((r) => setTimeout(r, backoffMs(attempt, 800, Math.random)));
  }
}

export { newIdempotencyKey };
