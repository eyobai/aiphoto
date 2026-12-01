import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { App } from './App';
import { queryClient } from './queryClient';

const kit = {
  shop_name: null,
  telegram_handle: '@saved',
  phone: null,
  colors: [],
  font_family: null,
  auto_apply: true,
  logo: null,
  updated_at: null,
};
let releaseKit: (() => void) | null = null;

beforeEach(() => {
  releaseKit = null;
  queryClient.clear();
  localStorage.setItem('aiphoto.device', 'dev_test');
  vi.stubGlobal(
    'fetch',
    vi.fn(async (req: Request) => {
      const json = (b: unknown) =>
        new Response(JSON.stringify(b), { status: 200, headers: { 'Content-Type': 'application/json' } });
      if (req.url.endsWith('/brand-kit')) {
        await new Promise<void>((r) => (releaseKit = r)); // the kit arrives late, as on a slow connection
        return json(kit);
      }
      return json({ user_id: 'u', plan: 'free', has_pro: false, locale: 'en', credits: 3 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

it('a brand kit arriving late does not wipe what the seller typed', async () => {
  render(
    <MemoryRouter initialEntries={['/brand']}>
      <App />
    </MemoryRouter>,
  );
  await userEvent.type(screen.getByLabelText('Shop name'), 'Abeba Shop');
  await vi.waitFor(() => expect(releaseKit).not.toBeNull());
  releaseKit!();
  await new Promise((r) => setTimeout(r, 20));
  expect(screen.getByLabelText('Shop name')).toHaveValue('Abeba Shop');
});

it('an untouched form shows the saved kit', async () => {
  render(
    <MemoryRouter initialEntries={['/brand']}>
      <App />
    </MemoryRouter>,
  );
  await vi.waitFor(() => expect(releaseKit).not.toBeNull());
  releaseKit!();
  expect(await screen.findByDisplayValue('@saved')).toBeInTheDocument();
});
