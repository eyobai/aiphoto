import { useState } from 'react';
import { errorMessage, isApiError } from '../api/errors';
import { formatPrice, startCheckout, useLedger, usePackages, type LedgerEntry } from '../api/payments';
import { newIdempotencyKey } from '../api/client';
import { useMe } from '../api/queries';
import { Shell } from '../components/Shell';
import { locale, t, tCount, tk } from '../i18n/i18n';
import { useLanguage } from '../i18n/useLanguage';

const KIND_LABEL: Record<string, string> = {
  grant: tk('Free credits'),
  topup: tk('Bought'),
  spend: tk('Used'),
  refund: tk('Refunded'),
  adjustment: tk('Correction'),
};

const REASON_LABEL: Record<string, string> = {
  ai_scene: tk('AI scene'),
  ai_voice: tk('Voice-over'),
  batch_scene_failed: tk('Batch photo failed'),
  video_failed: tk('Video failed'),
  starter: tk('Welcome gift'),
};

function entryLabel(e: LedgerEntry): string {
  const kind = t(KIND_LABEL[e.kind] ?? e.kind);
  const reason = e.reason.startsWith('purchase:') ? null : REASON_LABEL[e.reason];
  return reason ? `${kind} · ${t(reason)}` : kind;
}

/** Balance, packages to buy (Chapa), and the credit history. */
export function CreditsPage() {
  const me = useMe();
  const packages = usePackages();
  const ledger = useLedger();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lang = useLanguage();

  const chapa = packages.data?.providers.find((p) => p.name === 'chapa');
  const canPay = chapa?.available ?? false;

  async function buy(code: string) {
    setBusy(code);
    setError(null);
    try {
      const payment = await startCheckout(code, newIdempotencyKey());
      if (!payment.checkout_url) throw new Error('no checkout url');
      window.location.assign(payment.checkout_url);
    } catch (e) {
      setError(
        isApiError(e, 'provider_unavailable')
          ? t('Payments are not available right now.')
          : isApiError(e, 'provider_error')
            ? t('The payment could not be opened. Please try again.')
            : errorMessage(e),
      );
      setBusy(null);
    }
  }

  return (
    <Shell>
      <h1 className="mb-1 text-lg font-semibold">{t('Credits')}</h1>
      <section className="mb-5 rounded-2xl bg-white p-4 shadow-sm">
        <p className="text-3xl font-semibold text-brand-700" data-testid="balance">
          ✦ {me.data ? me.data.credits.toLocaleString(locale()) : '…'}
        </p>
        <p className="text-sm text-black/60">{t('One AI scene or one voice-over uses 1 credit.')}</p>
        {me.data?.has_pro && me.data.pro_until && (
          <p className="mt-2 text-sm text-brand-700">
            ★{' '}
            {t('Pro until {date}: no watermark.', {
              date: new Date(me.data.pro_until).toLocaleDateString(locale()),
            })}
          </p>
        )}
      </section>

      <h2 className="mb-2 font-semibold">{t('Buy credits')}</h2>
      {chapa?.test_mode && (
        <p className="mb-2 rounded-xl bg-amber-100 px-3 py-2 text-sm text-amber-900">
          {t('Test mode: no real money is taken.')}
        </p>
      )}
      {packages.isError && <p className="text-sm text-red-700">{errorMessage(packages.error)}</p>}
      <ul className="mb-2 flex flex-col gap-2">
        {packages.data?.packages.map((p) => (
          <li key={p.code} className="flex items-center gap-3 rounded-2xl bg-white p-4 shadow-sm">
            <div className="flex-1">
              <p className="font-medium">{p.name[lang] ?? p.name.en}</p>
              <p className="text-sm text-black/60">
                ✦ {tCount(p.credits, '{count} credit', '{count} credits')}
                {p.pro_days > 0 &&
                  ` · ★ ${tCount(p.pro_days, '{count} day without watermark', '{count} days without watermark')}`}
              </p>
            </div>
            <button
              type="button"
              className="h-11 min-w-28 rounded-xl bg-brand-500 px-4 font-medium text-white disabled:opacity-40"
              disabled={!canPay || busy !== null}
              onClick={() => void buy(p.code)}
            >
              {busy === p.code ? t('Opening…') : formatPrice(p.price_minor, p.currency)}
            </button>
          </li>
        ))}
      </ul>
      {error && (
        <p className="mb-2 text-sm text-red-700" role="alert">
          {error}
        </p>
      )}
      <p className="mb-6 text-sm text-black/60">
        {canPay
          ? t('Pay with Telebirr, CBE Birr, M-Pesa or a bank card through Chapa.')
          : packages.data && t('Payments are not available right now.')}{' '}
        {t('Telebirr direct: coming soon.')}
      </p>

      <h2 className="mb-2 font-semibold">{t('History')}</h2>
      <ul className="flex flex-col divide-y divide-black/5 rounded-2xl bg-white shadow-sm">
        {ledger.data?.entries.map((e) => (
          <li key={e.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
            <span className="flex-1">
              {entryLabel(e)}
              <span className="block text-xs text-black/50">
                {new Date(e.created_at).toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short' })}
              </span>
            </span>
            <span className={e.delta > 0 ? 'font-medium text-brand-700' : 'text-black/70'}>
              {e.delta > 0 ? `+${e.delta}` : e.delta}
            </span>
          </li>
        ))}
        {ledger.data?.entries.length === 0 && (
          <li className="px-4 py-3 text-sm text-black/60">{t('Nothing yet.')}</li>
        )}
      </ul>
    </Shell>
  );
}
