import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { language, t } from './i18n/i18n';
import { session } from './state/session';

beforeEach(() => {
  localStorage.setItem('aiphoto.device', 'dev_test');
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({ user_id: 'u', plan: 'free', has_pro: false, locale: 'am', credits: 3 }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
    ),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  language.set('en');
  session.reset();
});

describe('home page', () => {
  it('shows the two ways in and the credit balance', async () => {
    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getByRole('button', { name: 'Take photo' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Choose from gallery' })).toBeInTheDocument();
    expect(await screen.findByText(/3 credits/)).toBeInTheDocument();
  });

  it('switches to Amharic', async () => {
    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Language' }));
    expect(screen.getByRole('button', { name: 'ፎቶ አንሳ' })).toBeInTheDocument();
    expect(t('Take photo')).toBe('ፎቶ አንሳ');
  });

  it('a picked photo starts the cut-out', async () => {
    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    );
    const file = new File(['x'], 'p.jpg', { type: 'image/jpeg' });
    await userEvent.upload(screen.getByTestId('gallery-input'), file);
    expect(session.get().file).toBe(file);
  });

  it('the editor without a photo sends people home', () => {
    render(
      <MemoryRouter initialEntries={['/editor']}>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getByRole('button', { name: 'Take photo' })).toBeInTheDocument();
  });
});
