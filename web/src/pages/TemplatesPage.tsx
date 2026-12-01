import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { loadLogo, toBrand, useBrandKit } from '../api/brand';
import { errorMessage } from '../api/errors';
import { useTemplates, type Template } from '../api/templates';
import { Shell } from '../components/Shell';
import { TemplatePreview } from '../components/TemplatePreview';
import type { ImageSource } from '../editor/renderer';
import { usesPrice } from '../editor/template';
import { cx } from '../lib/cx';
import { t, tk } from '../i18n/i18n';
import { useLanguage } from '../i18n/useLanguage';
import { session } from '../state/session';

const CATEGORIES: [string, string][] = [
  ['all', tk('All')],
  ['new', tk('New stock')],
  ['sale', tk('Sale')],
  ['price', tk('Price tag')],
  ['holiday', tk('Holidays')],
];

export function TemplatesPage() {
  const lang = useLanguage();
  const navigate = useNavigate();
  const templates = useTemplates();
  const kit = useBrandKit();
  const brand = useMemo(() => toBrand(kit.data), [kit.data]);
  const [logo, setLogo] = useState<[string, ImageSource] | null>(null);
  const [category, setCategory] = useState('all');
  const [chosen, setChosen] = useState<Template | null>(null);
  const [price, setPrice] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    void loadLogo(kit.data)
      .then(setLogo)
      .catch(() => setLogo(null));
  }, [kit.data]);

  const shown = (templates.data ?? []).filter((x) => category === 'all' || x.category === category);

  const start = (file: File | undefined) => {
    if (!file || !chosen) return;
    session.start(file, { slug: chosen.slug, doc: chosen.document, price });
    navigate('/cutout');
  };

  return (
    <Shell>
      <h1 className="mb-3 text-lg font-semibold">{t('Templates')}</h1>
      <div className="mb-3 flex gap-2 overflow-x-auto pb-1" role="group" aria-label={t('Categories')}>
        {CATEGORIES.map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={category === id}
            onClick={() => setCategory(id)}
            className={cx(
              'shrink-0 rounded-full px-3 py-1 text-sm',
              category === id ? 'bg-ink text-white' : 'bg-white',
            )}
          >
            {t(label)}
          </button>
        ))}
      </div>
      {templates.isError && <p role="alert">{errorMessage(templates.error)}</p>}
      {templates.isPending && <p>{t('Loading…')}</p>}
      <div className="grid grid-cols-2 gap-3">
        {shown.map((tpl) => (
          <button
            key={tpl.slug}
            type="button"
            onClick={() => {
              setChosen(tpl);
              setPrice('');
            }}
            className={cx(
              'rounded-2xl p-1.5 text-left',
              chosen?.slug === tpl.slug ? 'bg-brand-500 text-white' : 'bg-white',
            )}
            aria-pressed={chosen?.slug === tpl.slug}
          >
            <TemplatePreview doc={tpl.document} brand={brand} logo={logo} width={200} />
            <span className="block px-1 pt-1.5 text-sm font-medium">{tpl.name[lang] ?? tpl.name.en}</span>
          </button>
        ))}
      </div>

      {chosen && (
        <div className="sticky bottom-0 mt-4 flex flex-col gap-2 rounded-2xl bg-white p-3 shadow-lg">
          {usesPrice(chosen.document) && (
            <label className="flex items-center gap-2">
              <span className="text-sm">{t('Price (birr)')}</span>
              <input
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                inputMode="numeric"
                maxLength={20}
                placeholder="1,500"
                className="flex-1 rounded-lg border border-black/15 px-3 py-2"
              />
            </label>
          )}
          <button
            type="button"
            className="h-12 rounded-xl bg-brand-500 font-medium text-white"
            onClick={() => fileInput.current?.click()}
          >
            {t('Use this template: add a photo')}
          </button>
          <input
            ref={fileInput}
            type="file"
            accept="image/*"
            hidden
            onChange={(e) => start(e.target.files?.[0])}
            data-testid="template-photo-input"
          />
        </div>
      )}
    </Shell>
  );
}
