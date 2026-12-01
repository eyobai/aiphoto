import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { brandKey, saveBrandKit, toBrand, useBrandKit, type BrandKit } from '../api/brand';
import { ApiError, errorMessage } from '../api/errors';
import { uploadImage } from '../api/transfer';
import { Shell } from '../components/Shell';
import { TemplatePreview } from '../components/TemplatePreview';
import { emptyDocument } from '../editor/document';
import type { ImageSource } from '../editor/renderer';
import { BRAND_LAYERS } from '../editor/template';
import { t } from '../i18n/i18n';

interface Form {
  shop_name: string;
  telegram_handle: string;
  phone: string;
  primary: string;
  secondary: string;
  auto_apply: boolean;
  logo_asset_id: string | null;
}

const fromKit = (k: BrandKit | undefined): Form => ({
  shop_name: k?.shop_name ?? '',
  telegram_handle: k?.telegram_handle ?? '',
  phone: k?.phone ?? '',
  primary: k?.colors[0] ?? '#0E7C5A',
  secondary: k?.colors[1] ?? '#F7B801',
  auto_apply: k?.auto_apply ?? true,
  logo_asset_id: k?.logo?.asset_id ?? null,
});

/** Make a logo small and PNG before upload: logos are shown at most ~400 px wide. */
async function prepareLogo(file: File): Promise<{ blob: Blob; bitmap: ImageBitmap }> {
  const probe = await createImageBitmap(file);
  const scale = Math.min(1, 600 / Math.max(probe.width, probe.height));
  const w = Math.round(probe.width * scale);
  const h = Math.round(probe.height * scale);
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  canvas.getContext('2d')!.drawImage(probe, 0, 0, w, h);
  probe.close();
  const blob = await new Promise<Blob>((res, rej) =>
    canvas.toBlob((b) => (b ? res(b) : rej(new Error('encode'))), 'image/png'),
  );
  return { blob, bitmap: await createImageBitmap(blob) };
}

export function BrandPage() {
  const kit = useBrandKit();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<Form>(fromKit(undefined));
  const [logo, setLogo] = useState<[string, ImageSource] | null>(null);
  const [uploading, setUploading] = useState(false);
  const [saved, setSaved] = useState(false);
  const [logoError, setLogoError] = useState<unknown>(null);

  // Load the saved kit into the form when it arrives (adjusting state during render, not in an effect), but never
  // over what the seller has already typed: on a slow connection the kit can arrive after they started.
  const [loadedFrom, setLoadedFrom] = useState<BrandKit | undefined>(undefined);
  const [dirty, setDirty] = useState(false);
  if (kit.data && kit.data !== loadedFrom && !dirty) {
    setLoadedFrom(kit.data);
    setForm(fromKit(kit.data));
  }

  useEffect(() => {
    const url = kit.data?.logo?.url;
    const id = kit.data?.logo?.asset_id;
    if (!url || !id) return;
    let cancelled = false;
    void fetch(url)
      .then((r) => r.blob())
      .then((b) => createImageBitmap(b))
      .then((bmp) => !cancelled && setLogo([id, bmp]))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [kit.data?.logo?.url, kit.data?.logo?.asset_id]);

  const save = useMutation({
    mutationFn: () =>
      saveBrandKit({
        shop_name: form.shop_name || null,
        telegram_handle: form.telegram_handle || null,
        phone: form.phone || null,
        colors: [form.primary, form.secondary],
        logo_asset_id: form.logo_asset_id,
        auto_apply: form.auto_apply,
        font_family: null,
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(brandKey, data);
      setDirty(false);
      setSaved(true);
    },
  });

  const onLogo = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setLogoError(null);
    try {
      const { blob, bitmap } = await prepareLogo(file);
      const id = await uploadImage(blob, 'logo');
      set('logo_asset_id', id);
      setLogo([id, bitmap]);
    } catch (e) {
      setLogoError(e);
    } finally {
      setUploading(false);
    }
  };

  const set = <K extends keyof Form>(k: K, v: Form[K]) => {
    setSaved(false);
    setDirty(true);
    setForm((f) => ({ ...f, [k]: v }));
  };

  const preview = useMemo(
    () => ({
      brand: toBrand({
        ...(kit.data ?? ({} as BrandKit)),
        shop_name: form.shop_name,
        telegram_handle: form.telegram_handle,
        phone: form.phone,
        colors: [form.primary, form.secondary],
        logo: form.logo_asset_id
          ? { asset_id: form.logo_asset_id, url: '', width: null, height: null }
          : null,
      }),
      doc: {
        ...emptyDocument('4:5'),
        background: {
          type: 'linear' as const,
          colors: ['#FDFBFB', '#EADBC8'] as [string, string],
          angle: 90,
        },
        layers: BRAND_LAYERS,
      },
    }),
    [form, kit.data],
  );

  const fieldError = save.error instanceof ApiError && save.error.code === 'invalid_input';

  return (
    <Shell>
      <h1 className="mb-1 text-lg font-semibold">{t('Brand kit')}</h1>
      <p className="mb-4 text-sm text-black/60">
        {t('Your shop details and logo, added to your photos and templates.')}
      </p>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <label className="flex flex-col gap-1">
          <span className="text-sm">{t('Shop name')}</span>
          <input
            value={form.shop_name}
            maxLength={80}
            onChange={(e) => set('shop_name', e.target.value)}
            className="rounded-xl border border-black/15 bg-white px-3 py-2.5"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-sm">{t('Telegram channel or username')}</span>
          <input
            value={form.telegram_handle}
            maxLength={33}
            placeholder="@myshop"
            onChange={(e) => set('telegram_handle', e.target.value)}
            className="rounded-xl border border-black/15 bg-white px-3 py-2.5"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-sm">{t('Phone')}</span>
          <input
            value={form.phone}
            maxLength={20}
            inputMode="tel"
            placeholder="0911 234 567"
            onChange={(e) => set('phone', e.target.value)}
            className="rounded-xl border border-black/15 bg-white px-3 py-2.5"
          />
        </label>
        <div className="flex items-center gap-4">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="color"
              value={form.primary}
              onChange={(e) => set('primary', e.target.value.toUpperCase())}
              className="size-10 rounded"
            />
            {t('Main colour')}
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="color"
              value={form.secondary}
              onChange={(e) => set('secondary', e.target.value.toUpperCase())}
              className="size-10 rounded"
            />
            {t('Second colour')}
          </label>
        </div>
        <label className="flex items-center gap-3">
          <span className="rounded-xl border border-black/15 bg-white px-4 py-2.5 text-sm">
            {uploading ? t('Uploading…') : form.logo_asset_id ? t('Change logo') : t('Add logo')}
          </span>
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="sr-only"
            onChange={(e) => void onLogo(e.target.files?.[0])}
            data-testid="logo-input"
          />
          {form.logo_asset_id && <span className="text-sm text-brand-700">✓ {t('Logo added')}</span>}
        </label>
        {logoError !== null && (
          <p className="text-sm text-red-700" role="alert">
            {errorMessage(logoError)}
          </p>
        )}
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={form.auto_apply}
            onChange={(e) => set('auto_apply', e.target.checked)}
            className="size-5 accent-brand-500"
          />
          {t('Add my logo and contacts to new photos automatically')}
        </label>

        <div className="mx-auto w-48">
          <TemplatePreview doc={preview.doc} brand={preview.brand} logo={logo} width={192} />
        </div>

        {save.isError && (
          <p className="text-sm text-red-700" role="alert">
            {fieldError
              ? t('Check the Telegram name (letters, numbers, _) and the phone number.')
              : errorMessage(save.error)}
          </p>
        )}
        <button
          type="submit"
          disabled={save.isPending || uploading}
          className="h-12 rounded-xl bg-brand-500 font-medium text-white disabled:opacity-40"
        >
          {save.isPending ? t('Saving…') : saved ? `✓ ${t('Saved')}` : t('Save brand kit')}
        </button>
      </form>
    </Shell>
  );
}
