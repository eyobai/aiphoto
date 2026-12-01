import { useEffect, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useMe } from '../api/queries';
import { Shell } from '../components/Shell';
import { config } from '../config';
import { productOf } from '../editor/document';
import { renderExport } from '../editor/export';
import { EXPORT_PRESETS, type ExportPreset } from '../editor/presets';
import { t, tCount } from '../i18n/i18n';
import { useSession } from '../state/session';

interface Rendered {
  preset: ExportPreset;
  file: File;
  url: string;
}

export function ExportPage() {
  const { doc } = useSession();
  const me = useMe();
  const [chosen, setChosen] = useState<Set<string>>(new Set(['instagram_portrait', 'story', 'telegram']));
  const [rendered, setRendered] = useState<Rendered[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => () => rendered.forEach((r) => URL.revokeObjectURL(r.url)), [rendered]);

  if (!productOf(doc)) return <Navigate to="/" replace />;
  const watermark = me.data?.has_pro ? undefined : config.appName;
  const canShare = typeof navigator.canShare === 'function';

  const render = async () => {
    setBusy(true);
    setError(false);
    try {
      const out: Rendered[] = [];
      for (const preset of EXPORT_PRESETS.filter((p) => chosen.has(p.slug))) {
        const file = await renderExport(preset, watermark);
        out.push({ preset, file, url: URL.createObjectURL(file) });
      }
      setRendered(out);
      return out;
    } catch {
      setError(true);
      return [];
    } finally {
      setBusy(false);
    }
  };

  const download = async () => {
    for (const r of await render()) {
      const a = document.createElement('a');
      a.href = r.url;
      a.download = r.file.name;
      a.click();
    }
  };

  const share = async () => {
    const files = (await render()).map((r) => r.file);
    if (files.length && navigator.canShare?.({ files })) {
      await navigator.share({ files }).catch(() => undefined); // cancelled by the user
    }
  };

  return (
    <Shell>
      <h1 className="mb-3 text-lg font-semibold">{t('Save your photos')}</h1>
      <fieldset className="flex flex-col gap-1 rounded-2xl bg-white p-3">
        <legend className="sr-only">{t('Sizes')}</legend>
        {EXPORT_PRESETS.map((p) => (
          <label key={p.slug} className="flex items-center gap-3 rounded-lg px-1 py-2">
            <input
              type="checkbox"
              className="size-5 accent-brand-500"
              checked={chosen.has(p.slug)}
              onChange={(e) => {
                const next = new Set(chosen);
                if (e.target.checked) next.add(p.slug);
                else next.delete(p.slug);
                setChosen(next);
              }}
            />
            <span className="flex-1">{t(p.label)}</span>
            <span className="text-sm text-black/50">
              {p.width} × {p.height}
            </span>
          </label>
        ))}
      </fieldset>
      {watermark && (
        <p className="mt-2 text-sm text-black/60">
          {t('Free plan: photos have a small mark in the corner.')}
        </p>
      )}
      <div className="mt-4 flex flex-col gap-3">
        <button
          type="button"
          disabled={busy || chosen.size === 0}
          onClick={() => void download()}
          className="h-13 rounded-2xl bg-brand-500 py-3 text-lg font-medium text-white disabled:opacity-40"
        >
          {busy ? t('Preparing…') : t('Download')}
        </button>
        {canShare && (
          <button
            type="button"
            disabled={busy || chosen.size === 0}
            onClick={() => void share()}
            className="rounded-2xl border border-black/15 bg-white py-3 text-lg font-medium disabled:opacity-40"
          >
            {t('Share to Telegram, TikTok…')}
          </button>
        )}
      </div>
      {error && (
        <p className="mt-3 text-red-700" role="alert">
          {t('Something went wrong. Please try again.')}
        </p>
      )}
      {rendered.length > 0 && (
        <section className="mt-6" aria-live="polite">
          <p className="mb-2 text-sm text-black/60">
            {tCount(rendered.length, '{count} photo ready', '{count} photos ready')}
          </p>
          <div className="grid grid-cols-3 gap-2">
            {rendered.map((r) => (
              <a key={r.preset.slug} href={r.url} download={r.file.name} className="block">
                <img
                  src={r.url}
                  alt={t(r.preset.label)}
                  className="w-full rounded-lg bg-white object-contain shadow-sm"
                />
              </a>
            ))}
          </div>
        </section>
      )}
    </Shell>
  );
}
