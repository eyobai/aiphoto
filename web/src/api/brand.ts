import { useQuery } from '@tanstack/react-query';
import type { Brand } from '../editor/template';
import type { ImageSource } from '../editor/renderer';
import { api, unwrap } from './client';
import type { components } from './schema';
import { downloadBlob } from './transfer';

export type BrandKit = components['schemas']['BrandKitOut'];
export type BrandKitIn = components['schemas']['BrandKitIn'];
export const brandKey = ['brand-kit'] as const;

export function useBrandKit() {
  return useQuery({ queryKey: brandKey, queryFn: () => unwrap(api.GET('/api/v1/brand-kit')) });
}

export const saveBrandKit = (body: BrandKitIn) => unwrap(api.PUT('/api/v1/brand-kit', { body }));

export function toBrand(kit: BrandKit | undefined): Brand {
  return {
    shop_name: kit?.shop_name ?? '',
    telegram: kit?.telegram_handle ?? '',
    phone: kit?.phone ?? '',
    colors: kit?.colors ?? [],
    logo: kit?.logo ? { asset_id: kit.logo.asset_id } : undefined,
  };
}

export const hasBrand = (kit: BrandKit | undefined): boolean =>
  !!kit && !!(kit.shop_name || kit.telegram_handle || kit.phone || kit.logo);

/** The decoded logo, for drawing in the editor. */
export async function loadLogo(kit: BrandKit | undefined): Promise<[string, ImageSource] | null> {
  if (!kit?.logo) return null;
  return [kit.logo.asset_id, await createImageBitmap(await downloadBlob(kit.logo.url))];
}
