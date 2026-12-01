import { tk } from '../i18n/i18n';
import { aspectValue, productOf, scaleLayer, WHITE, type EditorDocument } from './document';

/** Export sizes, mirroring backend/app/compositing/presets.py. */
export interface ExportPreset {
  slug: string;
  label: string; // English key, shown with t()
  width: number;
  height: number;
}

export const EXPORT_PRESETS: readonly ExportPreset[] = [
  { slug: 'instagram_square', label: tk('Instagram / Facebook 1:1'), width: 1080, height: 1080 },
  { slug: 'instagram_portrait', label: tk('Instagram / Facebook 4:5'), width: 1080, height: 1350 },
  { slug: 'story', label: tk('TikTok / Stories 9:16'), width: 1080, height: 1920 },
  { slug: 'telegram', label: tk('Telegram post'), width: 1024, height: 1280 },
  { slug: 'marketplace_white', label: tk('White background (marketplace)'), width: 2000, height: 2000 },
];

/**
 * Re-fit a document designed at one aspect ratio to another. Positions are fractions, so they carry over. Sizes are
 * fractions of the width; when the target is relatively shorter, they shrink so each layer keeps its share of the
 * canvas *height* (nothing grows off the bottom).
 */
export function adaptToAspect(doc: EditorDocument, targetAspect: number): EditorDocument {
  const f = Math.min(1, aspectValue(doc.aspect) / targetAspect);
  if (f === 1) return doc;
  return { ...doc, layers: doc.layers.map((l) => scaleLayer(l, f)) };
}

/** Marketplace format: product only, centred, 85% of the frame, pure white, no shadow, no text. */
export function marketplaceDocument(doc: EditorDocument, productAspect: number): EditorDocument {
  const product = productOf(doc);
  const base = { ...doc, aspect: '1:1', background: WHITE };
  if (!product) return { ...base, layers: [] };
  const width = productAspect >= 1 ? 0.85 : 0.85 * productAspect;
  return { ...base, layers: [{ ...product, x: 0.5, y: 0.5, rotation: 0, width, shadow: 'none' }] };
}

export function documentForPreset(
  doc: EditorDocument,
  preset: ExportPreset,
  productAspect: number,
): EditorDocument {
  return preset.slug === 'marketplace_white'
    ? marketplaceDocument(doc, productAspect)
    : adaptToAspect(doc, preset.width / preset.height);
}
