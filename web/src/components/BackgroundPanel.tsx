import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, newIdempotencyKey, unwrap } from '../api/client';
import { ApiError, errorMessage, isApiError } from '../api/errors';
import { BuyCreditsLink } from './BuyCreditsLink';
import { meKey, useMe, useScenePresets } from '../api/queries';
import { downloadBlob, waitForJob } from '../api/transfer';
import { config } from '../config';
import type { Background } from '../editor/document';
import { GRADIENTS, SOLID_COLORS } from '../editor/palette';
import { cx } from '../lib/cx';
import { t, tCount } from '../i18n/i18n';
import { useLanguage } from '../i18n/useLanguage';
import { session, useSession } from '../state/session';

const css = (bg: Background): string =>
  bg.type === 'solid'
    ? bg.colors[0]
    : bg.type === 'linear'
      ? `linear-gradient(180deg, ${bg.colors[0]}, ${bg.colors[1]})`
      : bg.type === 'radial'
        ? `radial-gradient(circle, ${bg.colors[0]}, ${bg.colors[1]})`
        : '#eee';

type Tab = 'colors' | 'gradients' | 'ai';

export function BackgroundPanel({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState<Tab>('colors');
  const tabs: [Tab, string][] = [
    ['colors', t('Colours')],
    ['gradients', t('Gradients')],
    ['ai', t('AI scene')],
  ];
  return (
    <section className="mt-3 rounded-2xl bg-white p-3 shadow-sm" aria-label={t('Background')}>
      <div className="mb-3 flex items-center gap-1" role="tablist">
        {tabs.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={cx('rounded-lg px-3 py-1.5 text-sm', tab === id ? 'bg-ink text-white' : 'bg-cream')}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
        <button
          type="button"
          className="ml-auto px-2 text-xl leading-none text-black/50"
          aria-label={t('Close')}
          onClick={onClose}
        >
          ×
        </button>
      </div>
      {tab === 'colors' && (
        <Swatches items={SOLID_COLORS.map((c): Background => ({ type: 'solid', colors: [c] }))} />
      )}
      {tab === 'gradients' && <Swatches items={GRADIENTS} />}
      {tab === 'ai' && <AiScene />}
    </section>
  );
}

function Swatches({ items }: { items: Background[] }) {
  return (
    <div className="grid grid-cols-6 gap-2">
      {items.map((bg, i) => (
        <button
          key={i}
          type="button"
          className="aspect-square rounded-xl border border-black/10"
          style={{ background: css(bg) }}
          aria-label={'colors' in bg ? bg.colors.join(' → ') : ''}
          onClick={() => session.setBackground(bg)}
        />
      ))}
    </div>
  );
}

function AiScene() {
  const lang = useLanguage();
  const presets = useScenePresets();
  const me = useMe();
  const { doc } = useSession();
  const queryClient = useQueryClient();
  const [preset, setPreset] = useState<string | null>(null);
  const [prompt, setPrompt] = useState('');

  const generate = useMutation({
    mutationFn: async () => {
      // A new seed per tap gives a new picture; the key makes a retry of this tap free.
      const job = await unwrap(
        api.POST('/api/v1/scenes', {
          body: {
            preset,
            prompt: prompt.trim() || null,
            aspect_ratio: doc.aspect as '1:1' | '4:5' | '9:16',
            size: '1K', // a soft background behind a sharp product looks fine; 1K keeps it cheap
            seed: Math.floor(Math.random() * 2 ** 31),
          },
          params: { header: { 'idempotency-key': newIdempotencyKey() } },
        }),
      );
      const done = await waitForJob(job);
      const url = done.result?.url as string | undefined;
      if (!url) throw ApiError.job('failed');
      const bitmap = await createImageBitmap(await downloadBlob(url));
      session.setBackgroundImage({ asset_id: String(done.result?.asset_id), url }, bitmap);
    },
    // Credits changed (spent, or refunded after a failure).
    onSettled: () => queryClient.invalidateQueries({ queryKey: meKey }),
  });

  const noCredits = me.data !== undefined && me.data.credits < config.creditsPerScene;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        {presets.data?.map((p) => (
          <button
            key={p.slug}
            type="button"
            aria-pressed={preset === p.slug}
            className={cx(
              'rounded-full border px-3 py-1 text-sm',
              preset === p.slug ? 'border-ink bg-ink text-white' : 'border-black/15',
            )}
            onClick={() => setPreset(preset === p.slug ? null : p.slug)}
          >
            {p.name[lang] ?? p.name.en}
          </button>
        ))}
      </div>
      <textarea
        value={prompt}
        maxLength={300}
        rows={2}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder={t('Describe a background, e.g. a wooden table in a cafe')}
        className="rounded-xl border border-black/15 p-3"
      />
      {generate.isPending ? (
        <div className="flex flex-col items-center gap-2 py-2" aria-live="polite">
          <div className="h-1.5 w-full overflow-hidden rounded bg-brand-100">
            <div className="h-full w-1/3 animate-[shimmer_1.4s_ease-in-out_infinite] bg-brand-500" />
          </div>
          <p className="text-sm">{t('Creating your scene… this takes 10–20 seconds.')}</p>
        </div>
      ) : (
        <button
          type="button"
          disabled={(!preset && !prompt.trim()) || noCredits}
          className="h-12 rounded-xl bg-brand-500 font-medium text-white disabled:opacity-40"
          onClick={() => generate.mutate()}
        >
          ✦ {t('Create scene')} · {tCount(config.creditsPerScene, '{count} credit', '{count} credits')}
        </button>
      )}
      {noCredits && (
        <p className="text-sm text-red-700">
          {t('You do not have enough credits for an AI scene.')} <BuyCreditsLink />
        </p>
      )}
      {generate.isError && (
        <p className="text-sm text-red-700" role="alert">
          {errorMessage(generate.error)}
          {isApiError(generate.error, 'insufficient_credits') && (
            <>
              {' '}
              <BuyCreditsLink />
            </>
          )}
        </p>
      )}
    </div>
  );
}
