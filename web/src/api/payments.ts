import { useQuery } from '@tanstack/react-query';
import { locale } from '../i18n/i18n';
import { api, newIdempotencyKey, unwrap } from './client';
import type { components } from './schema';

export type CreditPackage = components['schemas']['PackageOut'];
export type Payment = components['schemas']['PaymentOut'];
export type LedgerEntry = components['schemas']['LedgerEntryOut'];

/** Prices come as santim (ETB × 100). Shown as "150 ብር" / "ETB 150" in the seller's language. */
export function formatPrice(minor: number, currency = 'ETB'): string {
  const amount = minor / 100;
  try {
    return new Intl.NumberFormat(locale(), {
      style: 'currency',
      currency,
      minimumFractionDigits: Number.isInteger(amount) ? 0 : 2,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toFixed(2)}`;
  }
}

export function usePackages() {
  return useQuery({
    queryKey: ['credit-packages'],
    queryFn: () => unwrap(api.GET('/api/v1/credit-packages')),
    staleTime: 300_000,
  });
}

export function useLedger() {
  return useQuery({
    queryKey: ['credits'],
    queryFn: () => unwrap(api.GET('/api/v1/credits', { params: { query: { limit: 30 } } })),
  });
}

/** Open a payment. The key is kept per click so a retried request never opens two payments. */
export function startCheckout(pkg: string, key: string = newIdempotencyKey()): Promise<Payment> {
  return unwrap(
    api.POST('/api/v1/payments/checkout', {
      params: { header: { 'idempotency-key': key } },
      body: { package: pkg, provider: 'chapa' },
    }),
  );
}

export function fetchPayment(txRef: string): Promise<Payment> {
  return unwrap(api.GET('/api/v1/payments/{tx_ref}', { params: { path: { tx_ref: txRef } } }));
}
