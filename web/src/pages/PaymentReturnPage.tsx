import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { fetchPayment } from '../api/payments';
import { meKey } from '../api/queries';
import { Shell } from '../components/Shell';
import { t, tCount } from '../i18n/i18n';

/** How long the page keeps asking before saying "we will add them when it arrives". */
const WAIT_MS = 120_000;

/** Chapa sends the seller back here. The server checks the payment with Chapa; we ask until it is settled. */
export function PaymentReturnPage() {
  const [params] = useSearchParams();
  const txRef = params.get('tx_ref') ?? '';
  const qc = useQueryClient();
  const [started] = useState(() => Date.now());

  const payment = useQuery({
    queryKey: ['payment', txRef],
    queryFn: () => fetchPayment(txRef),
    enabled: txRef !== '',
    retry: 2,
    refetchInterval: (q) =>
      q.state.data?.status === 'pending' && Date.now() - started < WAIT_MS ? 3000 : false,
  });
  const status = payment.data?.status;

  const [timedOut, setTimedOut] = useState(false);
  useEffect(() => {
    const id = setTimeout(() => setTimedOut(true), WAIT_MS);
    return () => clearTimeout(id);
  }, []);
  const gaveUp = status === 'pending' && timedOut;

  useEffect(() => {
    if (status === 'paid') {
      void qc.invalidateQueries({ queryKey: meKey });
      void qc.invalidateQueries({ queryKey: ['credits'] });
    }
  }, [status, qc]);

  return (
    <Shell>
      <div className="mt-8 flex flex-col items-center gap-3 text-center" role="status">
        {(!txRef || payment.isError) && <p>{t('We could not find this payment.')}</p>}
        {txRef && !payment.data && !payment.isError && <p>{t('Checking your payment…')}</p>}
        {status === 'pending' && !gaveUp && (
          <>
            <div className="size-8 animate-spin rounded-full border-4 border-brand-200 border-t-brand-500" />
            <p>{t('Checking your payment…')}</p>
          </>
        )}
        {gaveUp && (
          <p>
            {t(
              'Your payment is not confirmed yet. If you paid, your credits will be added within a few minutes.',
            )}
          </p>
        )}
        {status === 'paid' && payment.data && (
          <>
            <p className="text-4xl">✓</p>
            <p className="text-lg font-semibold">{t('Payment received')}</p>
            <p>
              {tCount(payment.data.credits, '{count} credit was added.', '{count} credits were added.')}
              {payment.data.pro_days > 0 &&
                ` ${tCount(payment.data.pro_days, 'No watermark for {count} day.', 'No watermark for {count} days.')}`}
            </p>
          </>
        )}
        {(status === 'failed' || status === 'expired') && (
          <p>{t('The payment was not completed. You can try again.')}</p>
        )}
        {status === 'review' && (
          <p>
            {t('We received a payment that does not match this order. We will check it and contact you.')}
          </p>
        )}
        <div className="mt-4 flex gap-3">
          <Link to="/credits" className="rounded-xl border border-black/15 px-4 py-2.5">
            {t('Credits')}
          </Link>
          <Link to="/" className="rounded-xl bg-brand-500 px-4 py-2.5 font-medium text-white">
            {t('Make a photo')}
          </Link>
        </div>
      </div>
    </Shell>
  );
}
