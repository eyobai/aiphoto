import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { toBrand, useBrandKit } from '../api/brand';
import { api, newIdempotencyKey, unwrap } from '../api/client';
import { ApiError, errorMessage, isApiError } from '../api/errors';
import { BuyCreditsLink } from '../components/BuyCreditsLink';
import { meKey, useScenePresets } from '../api/queries';
import { useTemplates } from '../api/templates';
import { uploadImage } from '../api/transfer';
import { Shell } from '../components/Shell';
import { TemplatePreview } from '../components/TemplatePreview';
import { compressPhoto } from '../cutout/photo';
import type { EditorDocument } from '../editor/document';
import { EXPORT_PRESETS } from '../editor/presets';
import { usesPrice } from '../editor/template';
import { cx } from '../lib/cx';
import { MAX_PHOTOS, sceneCredits, type Preset } from '../lib/batch';
import { mapLimit } from '../lib/pool';
import { t, tCount } from '../i18n/i18n';
import { useLanguage } from '../i18n/useLanguage';

type BackgroundChoice = 'template' | 'white' | 'scene';

export function BatchPage() {
  const lang = useLanguage();
  const queryClient = useQueryClient();
  const templates = useTemplates();
  const scenes = useScenePresets();
  const kit = useBrandKit();
  const brand = useMemo(() => toBrand(kit.data), [kit.data]);
  const [files, setFiles] = useState<File[]>([]);
  const [tooMany, setTooMany] = useState(false);
  const [slug, setSlug] = useState<string | null>(null);
  const [bgChoice, setBgChoice] = useState<BackgroundChoice>('template');
  const [scene, setScene] = useState<string>('wood-table');
  const [price, setPrice] = useState('');
  const [presets, setPresets] = useState<Set<Preset>>(new Set(['instagram_portrait', 'telegram']));
  const [uploads, setUploads] = useState<number[]>([]);
  const [phase, setPhase] = useState<'pick' | 'uploading' | 'running'>('pick');
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews]);

  const template = templates.data?.find((x) => x.slug === slug) ?? templates.data?.[0];
  const cost = bgChoice === 'scene' ? sceneCredits([...presets]) : 0;

  const batch = useQuery({
    queryKey: ['batch', jobId],
    enabled: !!jobId,
    queryFn: () => unwrap(api.GET('/api/v1/batches/{job_id}', { params: { path: { job_id: jobId! } } })),
    refetchInterval: (q) =>
      q.state.data && ['succeeded', 'failed'].includes(q.state.data.status) ? false : 2000,
  });
  useEffect(() => {
    if (batch.data?.status === 'succeeded' || batch.data?.status === 'failed')
      void queryClient.invalidateQueries({ queryKey: meKey });
  }, [batch.data?.status, queryClient]);

  const pick = (list: FileList | null) => {
    const all = [...(list ?? [])];
    setTooMany(all.length > MAX_PHOTOS);
    setFiles(all.slice(0, MAX_PHOTOS));
  };

  const start = async () => {
    if (!template || !files.length) return;
    setError(null);
    setPhase('uploading');
    setUploads(files.map(() => 0));
    try {
      const ids = await mapLimit(files, 2, async (file, i) => {
        const jpeg = await compressPhoto(file);
        return uploadImage(jpeg, 'original', (f) => setUploads((u) => u.map((v, j) => (j === i ? f : v))));
      });
      const doc: EditorDocument =
        bgChoice === 'white'
          ? { ...template.document, background: { type: 'solid', colors: ['#FFFFFF'] } }
          : bgChoice === 'scene'
            ? {
                ...template.document,
                background: { type: 'scene', preset: scene, seed: Math.floor(Math.random() * 2 ** 31) },
              }
            : template.document;
      const created = await unwrap(
        api.POST('/api/v1/batches', {
          body: { asset_ids: ids, document: doc as never, presets: [...presets], price },
          params: { header: { 'idempotency-key': newIdempotencyKey() } },
        }),
      );
      setJobId(created.job_id);
      setPhase('running');
    } catch (e) {
      setError(e);
      setPhase('pick');
    }
  };

  if (phase !== 'pick') {
    const data = batch.data;
    const done = data?.items.filter((i) => i.status === 'succeeded' || i.status === 'failed').length ?? 0;
    const uploaded = uploads.filter((u) => u >= 1).length;
    return (
      <Shell>
        <h1 className="mb-3 text-lg font-semibold">{t('Batch')}</h1>
        <div
          className="mb-3 h-2 overflow-hidden rounded bg-brand-100"
          role="progressbar"
          aria-valuenow={data?.progress ?? 0}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div
            className="h-full bg-brand-500 transition-all"
            style={{
              width: `${phase === 'uploading' ? (uploaded / files.length) * 30 : 30 + (data?.progress ?? 0) * 0.7}%`,
            }}
          />
        </div>
        <p className="mb-4 text-sm" aria-live="polite">
          {phase === 'uploading'
            ? t('Sending photos… {done} of {total}', { done: uploaded, total: files.length })
            : data?.status === 'succeeded'
              ? t('Done: {ok} of {total} photos ready.', {
                  ok: data.items.filter((i) => i.status === 'succeeded').length,
                  total: data.items.length,
                })
              : data?.status === 'failed'
                ? errorMessage(ApiError.job(data.error ?? 'failed'))
                : t('Making your photos… {done} of {total}', { done, total: files.length })}
        </p>
        {data?.zip_url && (
          <a
            href={data.zip_url}
            className="mb-4 block h-12 rounded-xl bg-brand-500 py-3 text-center font-medium text-white"
            download
          >
            {t('Download all (zip)')}
          </a>
        )}
        <ul className="grid grid-cols-4 gap-2">
          {files.map((f, i) => {
            const item = data?.items.find((x) => x.position === i);
            const out = item?.outputs[0];
            return (
              <li key={f.name + i} className="relative aspect-square overflow-hidden rounded-lg bg-white">
                <img
                  src={out?.url ?? previews[i]}
                  alt=""
                  className={cx('size-full object-cover', !out && 'opacity-50')}
                />
                <span className="absolute right-1 bottom-1 rounded bg-white/90 px-1 text-xs">
                  {item?.status === 'succeeded'
                    ? '✓'
                    : item?.status === 'failed'
                      ? '✗'
                      : phase === 'uploading'
                        ? `${Math.round((uploads[i] ?? 0) * 100)}%`
                        : '…'}
                </span>
              </li>
            );
          })}
        </ul>
      </Shell>
    );
  }

  return (
    <Shell>
      <h1 className="mb-1 text-lg font-semibold">{t('Batch')}</h1>
      <p className="mb-4 text-sm text-black/60">{t('The same design on up to 20 product photos at once.')}</p>

      <label className="mb-1 block rounded-xl border-2 border-dashed border-black/20 bg-white p-4 text-center">
        <span className="font-medium">
          {files.length
            ? tCount(files.length, '{count} photo chosen', '{count} photos chosen')
            : t('Choose photos')}
        </span>
        <input
          type="file"
          accept="image/*"
          multiple
          className="sr-only"
          onChange={(e) => pick(e.target.files)}
          data-testid="batch-input"
        />
      </label>
      {tooMany && <p className="mb-2 text-sm text-red-700">{t('Only the first 20 photos are used.')}</p>}
      {files.length > 0 && (
        <div className="mb-4 grid grid-cols-6 gap-1.5">
          {previews.map((u, i) => (
            <img
              key={u}
              src={u}
              alt={t('Photo {n}', { n: i + 1 })}
              className="aspect-square rounded-md object-cover"
            />
          ))}
        </div>
      )}

      <h2 className="mt-3 mb-2 font-medium">{t('Design')}</h2>
      <div className="flex gap-2 overflow-x-auto pb-2">
        {templates.data?.map((tpl) => (
          <button
            key={tpl.slug}
            type="button"
            aria-pressed={template?.slug === tpl.slug}
            onClick={() => setSlug(tpl.slug)}
            className={cx(
              'w-28 shrink-0 rounded-xl p-1 text-left',
              template?.slug === tpl.slug ? 'bg-brand-500 text-white' : 'bg-white',
            )}
          >
            <TemplatePreview doc={tpl.document} brand={brand} width={104} />
            <span className="block truncate px-0.5 pt-1 text-xs">{tpl.name[lang] ?? tpl.name.en}</span>
          </button>
        ))}
      </div>
      {template && usesPrice(template.document) && (
        <label className="mt-2 flex items-center gap-2">
          <span className="text-sm">{t('Price (birr)')}</span>
          <input
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            maxLength={20}
            placeholder="1,500"
            className="flex-1 rounded-lg border border-black/15 bg-white px-3 py-2"
          />
        </label>
      )}

      <h2 className="mt-4 mb-2 font-medium">{t('Background')}</h2>
      <div className="flex flex-wrap gap-2" role="group" aria-label={t('Background')}>
        {(
          [
            ['template', t("Template's background")],
            ['white', t('White')],
            ['scene', t('AI scene')],
          ] as [BackgroundChoice, string][]
        ).map(([v, label]) => (
          <button
            key={v}
            type="button"
            aria-pressed={bgChoice === v}
            onClick={() => setBgChoice(v)}
            className={cx(
              'rounded-lg px-3 py-1.5 text-sm',
              bgChoice === v ? 'bg-ink text-white' : 'bg-white',
            )}
          >
            {label}
          </button>
        ))}
      </div>
      {bgChoice === 'scene' && (
        <select
          value={scene}
          onChange={(e) => setScene(e.target.value)}
          className="mt-2 w-full rounded-lg border border-black/15 bg-white px-3 py-2"
          aria-label={t('AI scene')}
        >
          {scenes.data?.map((s) => (
            <option key={s.slug} value={s.slug}>
              {s.name[lang] ?? s.name.en}
            </option>
          ))}
        </select>
      )}

      <h2 className="mt-4 mb-2 font-medium">{t('Sizes')}</h2>
      <div className="flex flex-col gap-1 rounded-xl bg-white p-2">
        {EXPORT_PRESETS.map((p) => (
          <label key={p.slug} className="flex items-center gap-3 px-1 py-1.5">
            <input
              type="checkbox"
              className="size-5 accent-brand-500"
              checked={presets.has(p.slug as Preset)}
              onChange={(e) => {
                const next = new Set(presets);
                if (e.target.checked) next.add(p.slug as Preset);
                else next.delete(p.slug as Preset);
                setPresets(next);
              }}
            />
            <span className="flex-1 text-sm">{t(p.label)}</span>
          </label>
        ))}
      </div>

      {error !== null && (
        <p className="mt-3 text-sm text-red-700" role="alert">
          {errorMessage(error)}
          {isApiError(error, 'insufficient_credits') && (
            <>
              {' '}
              <BuyCreditsLink />
            </>
          )}
        </p>
      )}
      <button
        type="button"
        disabled={!files.length || !presets.size || !template}
        onClick={() => void start()}
        className="mt-4 h-13 rounded-2xl bg-brand-500 py-3 text-lg font-medium text-white disabled:opacity-40"
      >
        {t('Make {count} photos', { count: files.length * presets.size })}
        {cost > 0 && ` · ✦ ${tCount(cost, '{count} credit', '{count} credits')}`}
      </button>
    </Shell>
  );
}
