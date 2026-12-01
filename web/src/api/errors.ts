import { t, tk } from '../i18n/i18n';

/**
 * A refusal from the API, a failed AI job, or a failure to reach the server (`status` 0, `code` NETWORK_ERROR).
 * `code` values come from the backend (FastAPI `detail.code` or a job's `error`).
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }

  static network(): ApiError {
    return new ApiError(0, 'NETWORK_ERROR', 'The server could not be reached');
  }

  static fromResponse(status: number, body: unknown): ApiError {
    const detail = (body as { detail?: unknown } | null)?.detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      const d = detail as Record<string, unknown>;
      return new ApiError(status, String(d.code ?? `HTTP_${status}`), String(d.code ?? 'error'), d);
    }
    const code =
      status === 402
        ? 'insufficient_credits'
        : status === 429
          ? 'rate_limited'
          : status === 422
            ? 'invalid_input'
            : `HTTP_${status}`;
    return new ApiError(status, code, typeof detail === 'string' ? detail : 'The request failed');
  }

  static job(code: string): ApiError {
    return new ApiError(200, code, `job failed: ${code}`);
  }
}

/** Wording shown to people. Codes without an entry get a generic sentence, never server text. */
const MESSAGES: Record<string, string> = {
  NETWORK_ERROR: tk('No internet connection. Try again when you are connected.'),
  insufficient_credits: tk('You do not have enough credits for an AI scene.'),
  rate_limited: tk('Too many requests. Wait a few minutes and try again.'),
  content_rejected: tk(
    'That background could not be made. Try a different description. Your credit was refunded.',
  ),
  all_providers_failed: tk('The AI service is not available right now. Your credit was refunded.'),
  provider_timeout: tk('The AI service took too long. Your credit was refunded.'),
  invalid_input: tk('Some of the details are not valid. Please check them and try again.'),
  timeout: tk('This is taking too long. Please try again.'),
  no_subject: tk('We could not find a product in this photo. Try a photo with the product in the middle.'),
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const entry = MESSAGES[error.code];
    if (entry) return t(entry);
  }
  return t('Something went wrong. Please try again.');
}

export function isApiError(error: unknown, ...codes: string[]): error is ApiError {
  return error instanceof ApiError && (codes.length === 0 || codes.includes(error.code));
}
