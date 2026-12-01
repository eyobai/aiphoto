import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { App } from './App';
import { formatPrice } from './api/payments';
import { queryClient } from './queryClient';

const packages = {
  packages: [
    {
      code: 'starter',
      name: { en: 'Starter', am: 'መነሻ' },
      credits: 10,
      pro_days: 0,
      price_minor: 15000,
      currency: 'ETB',
    },
    {
      code: 'pro_month',
      name: { en: 'Pro month', am: 'ፕሮ ወር' },
      credits: 60,
      pro_days: 30,
      price_minor: 90000,
      currency: 'ETB',
    },
  ],
  providers: [
    { name: 'chapa', available: true, test_mode: true },
    { name: 'telebirr', available: false, test_mode: false },
  ],
};
const payment = (status: string) => ({
  tx_ref: 'aip-1', status, provider: 'chapa', package: 'starter', credits: 10, pro_days: 0, amount_minor: 15000,
  currency: 'ETB', test_mode: true, checkout_url: status === 'pending' ? 'https://checkout.chapa.co/aip-1' : null,
  created_at: '2026-12-01T10:00:00Z', paid_at: null,
}); // prettier-ignore

let paymentStatuses: string[] = [];
let checkoutBody: unknown = null;
let checkoutKey: string | null = null;
const assign = vi.fn();

beforeEach(() => {
  queryClient.clear();
  paymentStatuses = [];
  checkoutBody = null;
  assign.mockReset();
  localStorage.setItem('aiphoto.device', 'dev_test');
  vi.stubGlobal('location', { ...window.location, assign });
  vi.stubGlobal(
    'fetch',
    vi.fn(async (req: Request) => {
      const json = (b: unknown, status = 200) =>
        new Response(JSON.stringify(b), { status, headers: { 'Content-Type': 'application/json' } });
      const path = new URL(req.url).pathname;
      if (path.endsWith('/credit-packages')) return json(packages);
      if (path.endsWith('/payments/checkout')) {
        checkoutBody = await req.json();
        checkoutKey = req.headers.get('idempotency-key');
        return json(payment('pending'), 201);
      }
      if (path.endsWith('/payments/aip-1')) return json(payment(paymentStatuses.shift() ?? 'paid'));
      if (path.endsWith('/credits'))
        return json({
          balance: 3,
          next_before_id: null,
          entries: [
            {
              id: 1,
              kind: 'grant',
              delta: 3,
              balance_after: 3,
              reason: 'starter',
              created_at: '2026-12-01T09:00:00Z',
            },
          ],
        });
      return json({ user_id: 'u', plan: 'free', has_pro: false, locale: 'en', credits: 3 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

it('shows ETB prices and sends the seller to Chapa', async () => {
  render(
    <MemoryRouter initialEntries={['/credits']}>
      <App />
    </MemoryRouter>,
  );
  expect(await screen.findByText('Starter')).toBeInTheDocument();
  expect(screen.getByText('Test mode: no real money is taken.')).toBeInTheDocument();
  expect(screen.getByText(/30 days without watermark/)).toBeInTheDocument();
  expect(await screen.findByText(/Welcome gift/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole('button', { name: formatPrice(15000) }));
  await vi.waitFor(() => expect(assign).toHaveBeenCalledWith('https://checkout.chapa.co/aip-1'));
  expect(checkoutBody).toEqual({ package: 'starter', provider: 'chapa' });
  expect(checkoutKey).toBeTruthy();
});

it('the return page waits for the payment to be confirmed', async () => {
  paymentStatuses = ['pending'];
  render(
    <MemoryRouter initialEntries={['/payments/return?tx_ref=aip-1']}>
      <App />
    </MemoryRouter>,
  );
  expect(await screen.findAllByText('Checking your payment…')).not.toHaveLength(0);
  expect(await screen.findByText('Payment received', undefined, { timeout: 5000 })).toBeInTheDocument();
  expect(screen.getByText('10 credits were added.')).toBeInTheDocument();
});

it('a payment that does not match is not shown as paid', async () => {
  paymentStatuses = ['review'];
  render(
    <MemoryRouter initialEntries={['/payments/return?tx_ref=aip-1']}>
      <App />
    </MemoryRouter>,
  );
  expect(await screen.findByText(/does not match this order/)).toBeInTheDocument();
  expect(screen.queryByText('Payment received')).not.toBeInTheDocument();
});

it('prices are birr, not santim', () => {
  expect(formatPrice(15000)).toMatch(/150/);
  expect(formatPrice(15000)).not.toMatch(/15,000|15000/);
  expect(formatPrice(1250)).toMatch(/12\.50/);
});
