import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { api, newIdempotencyKey, unwrap } from '../api/client';
import { ApiError, errorMessage, isApiError } from '../api/errors';
import { BuyCreditsLink } from '../components/BuyCreditsLink';
import { meKey, useMe } from '../api/queries';
import type { components } from '../api/schema';
import { downloadBlob, uploadImage } from '../api/transfer';
import { Shell } from '../components/Shell';
import { compressPhoto } from '../cutout/photo';
import { cx } from '../lib/cx';
import { mapLimit } from '../lib/pool';
import { t, tCount, tk } from '../i18n/i18n';
import { useLanguage } from '../i18n/useLanguage';

type Brief = components['schemas']['Brief'];
type Angle = components['schemas']['Angle'];
type Storyboard = components['schemas']['Storyboard'];
type Shot = components['schemas']['Shot'];

const MAX_PHOTOS = 6;
const VIBES: [Brief['vibe'], string][] = [
  ['energetic', tk('Energetic')],
  ['calm', tk('Calm')],
  ['luxury', tk('Luxury')],
  ['festive', tk('Festive')],
];
const MOTIONS: [Shot['motion'], string][] = [
  ['push_in', tk('Zoom in')],
  ['pull_out', tk('Zoom out')],
  ['pan_left', tk('Slide left')],
  ['pan_right', tk('Slide right')],
  ['rise', tk('Rise up')],
  ['spin_in', tk('Spin in')],
  ['float', tk('Float')],
];
const MUSIC: [Storyboard['music'], string][] = [
  ['upbeat', tk('Upbeat')],
  ['calm', tk('Calm')],
  ['festive', tk('Festive')],
  ['none', tk('No music')],
];

const creditsFor = (sb: Storyboard) => (sb.background.type === 'scene' ? 1 : 0) + (sb.voiceover ? 1 : 0);

/** Photos are compressed and uploaded in the background while the seller answers the questions. Started from the
 * file picker's event; a newer selection supersedes an older one still uploading. */
function usePhotoUploads() {
  const [ids, setIds] = useState<(string | null)[]>([]);
  const [error, setError] = useState<unknown>(null);
  const start = (files: File[]) => {
    const mine = ++runs.latest;
    setIds(files.map(() => null));
    setError(null);
    void mapLimit(files, 2, async (file, i) => {
      const id = await uploadImage(await compressPhoto(file), 'original');
      if (runs.latest === mine) setIds((prev) => prev.map((v, j) => (j === i ? id : v)));
      return id;
    }).catch((e) => runs.latest === mine && setError(e));
  };
  const ready = ids.length > 0 && ids.every((x) => x !== null);
  return { start, ids: ids as string[], ready, done: ids.filter(Boolean).length, error };
}
const runs = { latest: 0 };

export function VideoPage() {
  const lang = useLanguage();
  const me = useMe();
  const queryClient = useQueryClient();
  const [files, setFiles] = useState<File[]>([]);
  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews]);
  const uploads = usePhotoUploads();

  const [brief, setBrief] = useState<Omit<Brief, 'photo_count' | 'accent'>>({
    product: '',
    audience: '',
    vibe: 'energetic',
    offer: '',
    price: '',
    language: lang,
    aspect: '9:16',
    duration: 8,
    use_ai_background: true,
    voiceover: true,
  });
  // Until the seller picks a language, follow what they type: Ge'ez script means an Amharic ad.
  const [languagePicked, setLanguagePicked] = useState(false);
  const typedAmharic = /[\u1200-\u137F]/.test(`${brief.product}${brief.audience}${brief.offer}`);
  const language: Brief['language'] = languagePicked ? brief.language : typedAmharic ? 'am' : brief.language;
  const [angles, setAngles] = useState<Angle[] | null>(null);
  const [chosen, setChosen] = useState<number | null>(null);
  const [board, setBoard] = useState<Storyboard | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);

  const director = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/v1/videos/director', {
          body: { ...brief, language, photo_count: Math.max(1, files.length) },
        }),
      ),
    onSuccess: (data) => {
      setAngles(data.angles);
      setChosen(null);
      setBoard(null);
    },
  });

  const create = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/v1/videos', {
          body: { asset_ids: uploads.ids, storyboard: board! },
          params: { header: { 'idempotency-key': newIdempotencyKey() } },
        }),
      ),
    onSuccess: (job) => setJobId(job.job_id),
  });

  const video = useQuery({
    queryKey: ['video', jobId],
    enabled: !!jobId,
    queryFn: () => unwrap(api.GET('/api/v1/videos/{job_id}', { params: { path: { job_id: jobId! } } })),
    refetchInterval: (q) =>
      q.state.data && ['succeeded', 'failed'].includes(q.state.data.status) ? false : 1500,
  });
  const finished = video.data?.status === 'succeeded' || video.data?.status === 'failed';
  useEffect(() => {
    if (finished) void queryClient.invalidateQueries({ queryKey: meKey });
  }, [finished, queryClient]);

  const set = <K extends keyof typeof brief>(k: K, v: (typeof brief)[K]) =>
    setBrief((b) => ({ ...b, [k]: v }));
  const cost = board ? creditsFor(board) : 0;
  const notEnough = me.data !== undefined && cost > me.data.credits;

  // ----------------------------------------------------------------------------- result
  if (jobId) {
    const v = video.data;
    return (
      <Shell>
        <h1 className="mb-3 text-lg font-semibold">{t('Your video')}</h1>
        {v?.status === 'succeeded' && v.video_url ? (
          <VideoResult url={v.video_url} poster={v.poster_url ?? undefined} aspect={board!.aspect} />
        ) : v?.status === 'failed' ? (
          <div role="alert" className="flex flex-col gap-3">
            <p>{errorMessage(ApiError.job(v.error ?? 'failed'))}</p>
            <button
              type="button"
              className="rounded-xl bg-brand-500 py-3 text-white"
              onClick={() => setJobId(null)}
            >
              {t('Back to the plan')}
            </button>
          </div>
        ) : (
          <div aria-live="polite" className="flex flex-col gap-3">
            <div
              className="h-2 overflow-hidden rounded bg-brand-100"
              role="progressbar"
              aria-valuenow={v?.progress ?? 0}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className="h-full bg-brand-500 transition-all" style={{ width: `${v?.progress ?? 2}%` }} />
            </div>
            <p className="text-sm">{t('Making your video… about 20–40 seconds.')}</p>
          </div>
        )}
        {v?.status === 'succeeded' && (
          <button
            type="button"
            className="mt-4 rounded-xl border border-black/15 bg-white py-3"
            onClick={() => setJobId(null)}
          >
            {t('Make another version')}
          </button>
        )}
      </Shell>
    );
  }

  return (
    <Shell>
      <h1 className="mb-1 text-lg font-semibold">{t('Video ad')}</h1>
      <p className="mb-4 text-sm text-black/60">
        {t('A short video from your product photos, for TikTok, Reels and Telegram.')}
      </p>

      {/* 1. Photos */}
      <Section n={1} title={t('Product photos')}>
        <label className="block rounded-xl border-2 border-dashed border-black/20 bg-white p-4 text-center">
          <span className="font-medium">
            {files.length
              ? tCount(files.length, '{count} photo chosen', '{count} photos chosen')
              : t('Choose 1 to 6 photos (front, side, close-up)')}
          </span>
          <input
            type="file"
            accept="image/*"
            multiple
            className="sr-only"
            data-testid="video-photos"
            onChange={(e) => {
              const picked = [...(e.target.files ?? [])].slice(0, MAX_PHOTOS);
              setFiles(picked);
              if (picked.length) uploads.start(picked);
              setAngles(null);
              setBoard(null);
            }}
          />
        </label>
        {files.length > 0 && (
          <div className="mt-2 flex gap-1.5">
            {previews.map((u, i) => (
              <div key={u} className="relative">
                <img src={u} alt={t('Photo {n}', { n: i + 1 })} className="size-14 rounded-md object-cover" />
                <span className="absolute right-0.5 bottom-0.5 rounded bg-white/90 px-1 text-[10px]">
                  {uploads.ids[i] ? '✓' : '…'}
                </span>
              </div>
            ))}
          </div>
        )}
        {uploads.error !== null && (
          <p className="mt-2 text-sm text-red-700" role="alert">
            {errorMessage(uploads.error)}
          </p>
        )}
      </Section>

      {/* 2. Questions */}
      <Section n={2} title={t('Tell the AI director')}>
        <div className="flex flex-col gap-3">
          <Field label={t('What is the product?')}>
            <input
              value={brief.product}
              maxLength={120}
              onChange={(e) => set('product', e.target.value)}
              placeholder={t('e.g. leather handbag')}
              className="input"
            />
          </Field>
          <Field label={t('Who is it for?')}>
            <input
              value={brief.audience}
              maxLength={120}
              onChange={(e) => set('audience', e.target.value)}
              placeholder={t('e.g. young women in Addis')}
              className="input"
            />
          </Field>
          <Chips label={t('Vibe')} options={VIBES} value={brief.vibe} onChange={(v) => set('vibe', v)} />
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Offer (optional)')}>
              <input
                value={brief.offer}
                maxLength={120}
                onChange={(e) => set('offer', e.target.value)}
                placeholder={t('e.g. 20% off this week')}
                className="input"
              />
            </Field>
            <Field label={t('Price (birr)')}>
              <input
                value={brief.price}
                maxLength={20}
                inputMode="numeric"
                onChange={(e) => set('price', e.target.value)}
                placeholder="1,500"
                className="input"
              />
            </Field>
          </div>
          <Chips
            label={t('Language')}
            options={[
              ['am', 'አማርኛ'],
              ['en', 'English'],
            ]}
            value={language}
            onChange={(v) => {
              setLanguagePicked(true);
              set('language', v);
            }}
            raw
          />
          <Chips
            label={t('Shape')}
            options={[
              ['9:16', tk('9:16 TikTok / Reels')],
              ['1:1', '1:1'],
              ['4:5', '4:5'],
              ['16:9', tk('16:9 YouTube')],
            ]}
            value={brief.aspect}
            onChange={(v) => set('aspect', v)}
          />
          <Chips
            label={t('Length')}
            options={[
              [5, '5 s'],
              [8, '8 s'],
              [10, '10 s'],
            ]}
            value={brief.duration}
            onChange={(v) => set('duration', v)}
            raw
          />
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-5 accent-brand-500"
              checked={brief.use_ai_background}
              onChange={(e) => set('use_ai_background', e.target.checked)}
            />
            {t('AI background scene')} · ✦ 1
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-5 accent-brand-500"
              checked={brief.voiceover}
              onChange={(e) => set('voiceover', e.target.checked)}
            />
            {t('AI voice-over')} · ✦ 1
          </label>
          <button
            type="button"
            disabled={!files.length || director.isPending}
            onClick={() => director.mutate()}
            className="h-12 rounded-xl bg-ink font-medium text-white disabled:opacity-40"
          >
            {director.isPending ? t('Thinking…') : angles ? t('Get new ideas') : t('Get 3 ideas')}
          </button>
          {director.isError && (
            <p className="text-sm text-red-700" role="alert">
              {errorMessage(director.error)}
            </p>
          )}
        </div>
      </Section>

      {/* 3. Angles + editing */}
      {angles && (
        <Section n={3} title={t('Choose an idea and adjust it')}>
          <div className="flex flex-col gap-2">
            {angles.map((a, i) => (
              <button
                key={a.key}
                type="button"
                aria-pressed={chosen === i}
                onClick={() => {
                  setChosen(i);
                  setBoard(structuredClone(a.storyboard));
                }}
                className={cx(
                  'rounded-xl p-3 text-left',
                  chosen === i ? 'bg-brand-500 text-white' : 'bg-white',
                )}
              >
                <span className="block font-medium">{a.title[lang] || a.title.en}</span>
                {a.why && lang === 'en' && <span className="block text-xs opacity-80">{a.why}</span>}
                <span className="mt-1 block text-sm opacity-90">
                  {a.storyboard.shots
                    .map((s) => s.headline)
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </button>
            ))}
          </div>
          {board && <BoardEditor board={board} photos={previews} onChange={setBoard} />}
        </Section>
      )}

      {board && (
        <div className="sticky bottom-0 mt-4 flex flex-col gap-2 rounded-2xl bg-cream/95 py-2 backdrop-blur">
          {notEnough && (
            <p className="text-sm text-red-700">
              {t('You do not have enough credits for this video. Turn off the AI scene or voice-over.')}{' '}
              <BuyCreditsLink />
            </p>
          )}
          {create.isError && (
            <p className="text-sm text-red-700" role="alert">
              {errorMessage(create.error)}
              {isApiError(create.error, 'insufficient_credits') && (
                <>
                  {' '}
                  <BuyCreditsLink />
                </>
              )}
            </p>
          )}
          <button
            type="button"
            disabled={!uploads.ready || create.isPending || notEnough}
            onClick={() => create.mutate()}
            className="h-13 rounded-2xl bg-brand-500 py-3 text-lg font-medium text-white disabled:opacity-40"
          >
            {!uploads.ready
              ? t('Sending photos… {done} of {total}', { done: uploads.done, total: files.length })
              : `${t('Make video')}${cost ? ` · ✦ ${tCount(cost, '{count} credit', '{count} credits')}` : ` · ${t('free')}`}`}
          </button>
        </div>
      )}
    </Shell>
  );
}

function BoardEditor({
  board,
  photos,
  onChange,
}: {
  board: Storyboard;
  photos: string[];
  onChange: (b: Storyboard) => void;
}) {
  const shot = (i: number, change: Partial<Shot>) =>
    onChange({ ...board, shots: board.shots.map((s, j) => (j === i ? { ...s, ...change } : s)) });
  return (
    <div className="mt-3 flex flex-col gap-3">
      {board.shots.map((s, i) => (
        <fieldset key={i} className="rounded-xl bg-white p-3">
          <legend className="px-1 text-sm font-medium">
            {t('Shot {n}', { n: i + 1 })} · {s.seconds.toFixed(1)} s
          </legend>
          <div className="flex gap-2">
            {photos.length > 1 && (
              <select
                value={s.photo}
                onChange={(e) => shot(i, { photo: Number(e.target.value) })}
                aria-label={t('Photo')}
                className="input w-20"
              >
                {photos.map((_, p) => (
                  <option key={p} value={p}>
                    📷 {p + 1}
                  </option>
                ))}
              </select>
            )}
            <select
              value={s.motion}
              onChange={(e) => shot(i, { motion: e.target.value as Shot['motion'] })}
              aria-label={t('Motion')}
              className="input flex-1"
            >
              {MOTIONS.map(([v, label]) => (
                <option key={v} value={v}>
                  {t(label)}
                </option>
              ))}
            </select>
            <select
              value={s.text_position}
              onChange={(e) => shot(i, { text_position: e.target.value as Shot['text_position'] })}
              aria-label={t('Text position')}
              className="input w-24"
            >
              <option value="top">{t('Top')}</option>
              <option value="bottom">{t('Bottom')}</option>
            </select>
          </div>
          <input
            value={s.headline}
            maxLength={60}
            onChange={(e) => shot(i, { headline: e.target.value })}
            aria-label={t('Headline')}
            placeholder={t('Headline')}
            className="input mt-2 w-full"
          />
          <input
            value={s.subline}
            maxLength={80}
            onChange={(e) => shot(i, { subline: e.target.value })}
            aria-label={t('Second line')}
            placeholder={t('Second line')}
            className="input mt-2 w-full"
          />
        </fieldset>
      ))}
      {board.voiceover && (
        <Field label={t('Voice-over script')}>
          <textarea
            value={board.voiceover.text}
            maxLength={300}
            rows={3}
            onChange={(e) =>
              onChange({ ...board, voiceover: { ...board.voiceover!, text: e.target.value || ' ' } })
            }
            className="input"
          />
          <div className="mt-1 flex gap-2 text-sm">
            {(['female', 'male'] as const).map((v) => (
              <label key={v} className="flex items-center gap-1">
                <input
                  type="radio"
                  name="voice"
                  checked={board.voiceover!.voice === v}
                  onChange={() => onChange({ ...board, voiceover: { ...board.voiceover!, voice: v } })}
                  className="accent-brand-500"
                />
                {v === 'female' ? t('Female voice') : t('Male voice')}
              </label>
            ))}
          </div>
        </Field>
      )}
      <Chips
        label={t('Music')}
        options={MUSIC}
        value={board.music}
        onChange={(music) => onChange({ ...board, music })}
      />
      <div className="grid grid-cols-2 gap-3">
        <Field label={t('Price on the last screen')}>
          <input
            value={board.end_card.price}
            maxLength={40}
            onChange={(e) => onChange({ ...board, end_card: { ...board.end_card, price: e.target.value } })}
            className="input"
          />
        </Field>
        <Field label={t('Call to action')}>
          <input
            value={board.end_card.cta}
            maxLength={40}
            onChange={(e) => onChange({ ...board, end_card: { ...board.end_card, cta: e.target.value } })}
            className="input"
          />
        </Field>
      </div>
    </div>
  );
}

function VideoResult({ url, poster, aspect }: { url: string; poster?: string; aspect: string }) {
  const [busy, setBusy] = useState(false);
  const file = async () =>
    new File([await downloadBlob(url)], `aiphoto-video-${Date.now()}.mp4`, { type: 'video/mp4' });
  const canShare = typeof navigator.canShare === 'function';
  return (
    <div className="flex flex-col gap-3">
      <video
        src={url}
        poster={poster}
        controls
        playsInline
        loop
        autoPlay
        muted
        className="mx-auto max-h-[60vh] rounded-xl bg-black"
        style={{ aspectRatio: aspect.replace(':', ' / ') }}
        data-testid="result-video"
      />
      <a href={url} download className="h-12 rounded-xl bg-brand-500 py-3 text-center font-medium text-white">
        {t('Download video')}
      </a>
      {canShare && (
        <button
          type="button"
          disabled={busy}
          className="rounded-xl border border-black/15 bg-white py-3 disabled:opacity-40"
          onClick={async () => {
            setBusy(true);
            try {
              const f = await file();
              if (navigator.canShare?.({ files: [f] }))
                await navigator.share({ files: [f] }).catch(() => undefined);
            } finally {
              setBusy(false);
            }
          }}
        >
          {t('Share to Telegram, TikTok…')}
        </button>
      )}
    </div>
  );
}

function Section({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <section className="mb-5">
      <h2 className="mb-2 flex items-center gap-2 font-medium">
        <span className="grid size-6 place-items-center rounded-full bg-ink text-xs text-white">{n}</span>
        {title}
      </h2>
      {children}
    </section>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-sm">{label}</span>
      {children}
    </label>
  );
}

function Chips<V extends string | number>({
  label,
  options,
  value,
  onChange,
  raw,
}: {
  label: string;
  options: [V, string][];
  value: V;
  onChange: (v: V) => void;
  raw?: boolean;
}) {
  return (
    <div role="group" aria-label={label}>
      <span className="mb-1 block text-sm">{label}</span>
      <div className="flex flex-wrap gap-2">
        {options.map(([v, text]) => (
          <button
            key={String(v)}
            type="button"
            aria-pressed={value === v}
            onClick={() => onChange(v)}
            className={cx('rounded-full px-3 py-1.5 text-sm', value === v ? 'bg-ink text-white' : 'bg-white')}
          >
            {raw ? text : t(text)}
          </button>
        ))}
      </div>
    </div>
  );
}
