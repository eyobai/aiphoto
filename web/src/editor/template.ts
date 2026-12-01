/**
 * Templates: a document with brand colours ("@primary"), text tokens ({{shop_name}} {{telegram}} {{phone}}
 * {{price}}), a brand-logo slot and a product slot. Same rules as backend/app/services/templates.py `resolve()`.
 */
import { placeProduct, type EditorDocument, type ImageRef, type Layer } from './document';

export interface Brand {
  shop_name: string;
  telegram: string;
  phone: string;
  colors: string[];
  logo?: ImageRef;
}

export const EMPTY_BRAND: Brand = { shop_name: '', telegram: '', phone: '', colors: [] };
const FALLBACK = { primary: '#0E7C5A', secondary: '#F7B801' } as const;
const TOKEN = /\{\{(shop_name|telegram|phone|price)\}\}/g;

export function fillText(text: string, values: Record<string, string>): string {
  const tokens = [...text.matchAll(TOKEN)].map((m) => m[1]);
  // A layer whose tokens are all empty is dropped: "{{price}} ብር" without a price must not leave "ብር".
  if (tokens.length && !tokens.some((t) => values[t])) return '';
  return text
    .replace(TOKEN, (_, name: string) => values[name] ?? '')
    .replace(/(\s*·\s*)+/g, ' · ')
    .replace(/^[\s·]+|[\s·]+$/g, '')
    .trim();
}

export const usesPrice = (doc: EditorDocument): boolean =>
  doc.layers.some((l) => l.type === 'text' && l.text.includes('{{price}}'));

/** Fill brand, price and product into a template. Empty text layers and logo slots without a logo are dropped. */
export function resolveTemplate(
  doc: EditorDocument,
  brand: Brand,
  product?: ImageRef,
  price = '',
): EditorDocument {
  const colors = {
    primary: brand.colors[0] || doc.defaults?.primary || FALLBACK.primary,
    secondary: brand.colors[1] || doc.defaults?.secondary || FALLBACK.secondary,
  };
  const color = (c: string | undefined) =>
    c?.startsWith('@') ? colors[c.slice(1) as 'primary' | 'secondary'] : c;
  const telegram =
    brand.telegram.trim() && !brand.telegram.trim().startsWith('@')
      ? `@${brand.telegram.trim()}`
      : brand.telegram.trim();
  const values = {
    shop_name: brand.shop_name.trim(),
    telegram,
    phone: brand.phone.trim(),
    price: price.trim(),
  };

  const bg = doc.background;
  const background =
    bg.type === 'solid' || bg.type === 'linear' || bg.type === 'radial'
      ? ({ ...bg, colors: bg.colors.map((c) => color(c)!) } as typeof bg)
      : bg;

  const layers: Layer[] = [];
  for (const layer of doc.layers) {
    if (layer.type === 'text') {
      const text = fillText(layer.text, values);
      if (text)
        layers.push({ ...layer, text, color: color(layer.color)!, background: color(layer.background) });
    } else if (layer.type === 'logo') {
      if (layer.image.brand !== 'logo') layers.push(layer);
      else if (brand.logo) layers.push({ ...layer, image: brand.logo });
    } else {
      layers.push(product ? { ...layer, image: product } : layer);
    }
  }
  const { defaults: _unused, ...rest } = doc;
  void _unused;
  return { ...rest, background, layers };
}

/** Put a cut-out into a resolved template: standard placement (same as everywhere), the template's shadow. */
export function withProduct(
  doc: EditorDocument,
  product: ImageRef,
  productAspect: number,
  canvasAspect: number,
): EditorDocument {
  const slot = doc.layers.find((l) => l.type === 'product');
  const placed = {
    ...placeProduct(product, productAspect, canvasAspect),
    ...(slot?.type === 'product' ? { shadow: slot.shadow } : {}),
  };
  const others = doc.layers.filter((l) => l.type !== 'product');
  // Keep the product where the slot was in the stack (normally at the bottom).
  const index = slot ? doc.layers.indexOf(slot) : 0;
  return { ...doc, layers: [...others.slice(0, index), placed, ...others.slice(index)] };
}

/** Brand footer + logo for designs started without a template (brand kit "auto-apply"). */
export const BRAND_LAYERS: Layer[] = [
  { id: 'brand-logo', type: 'logo', x: 0.1, y: 0.07, rotation: 0, width: 0.14, image: { brand: 'logo' } },
  {
    id: 'brand-footer',
    type: 'text',
    x: 0.5,
    y: 0.94,
    rotation: 0,
    text: '{{shop_name}} · {{telegram}} · {{phone}}',
    font: 'NotoSansEthiopic',
    bold: false,
    size: 0.032,
    color: '#3A2E2A',
    align: 'center',
  },
];
