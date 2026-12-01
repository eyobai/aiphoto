/**
 * Retries requests that are safe to repeat when the connection drops or a server hiccups.
 *
 * Safe = GET/HEAD/PUT (the storage upload is a PUT of the same bytes), or any request with an `Idempotency-Key`
 * header (the backend returns the same job for the same key). Exponential backoff with jitter: ~1s, 2s, 4s, 8s.
 */
export interface RetryOptions {
  retries?: number;
  baseDelayMs?: number;
  sleep?: (ms: number) => Promise<void>;
  random?: () => number;
}

const RETRY_STATUSES = new Set([408, 502, 503, 504]);

export function isSafeToRepeat(request: Request): boolean {
  const m = request.method.toUpperCase();
  return m === 'GET' || m === 'HEAD' || m === 'PUT' || request.headers.has('Idempotency-Key');
}

export function backoffMs(attempt: number, baseDelayMs: number, random: () => number): number {
  const jitter = 1 + (random() * 0.6 - 0.3);
  return Math.round(baseDelayMs * 2 ** attempt * jitter);
}

const defaultSleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

export async function fetchWithRetry(
  request: Request,
  fetcher: (r: Request) => Promise<Response>,
  { retries = 4, baseDelayMs = 1000, sleep = defaultSleep, random = Math.random }: RetryOptions = {},
): Promise<Response> {
  const safe = isSafeToRepeat(request);
  for (let attempt = 0; ; attempt++) {
    // A request body can be read only once: send a clone so the original stays available for a retry.
    const sending = safe && attempt < retries ? request.clone() : request;
    try {
      const response = await fetcher(sending);
      if (!safe || attempt >= retries || !RETRY_STATUSES.has(response.status)) return response;
    } catch (error) {
      if (!safe || attempt >= retries) throw error;
    }
    await sleep(backoffMs(attempt, baseDelayMs, random));
  }
}
