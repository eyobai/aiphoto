import { useEffect, useRef } from 'react';
import { aspectValue, type EditorDocument } from '../editor/document';
import { loadDocumentFonts, paintDocument, type ImageSource } from '../editor/renderer';
import { resolveTemplate, withProduct, type Brand } from '../editor/template';

let silhouette: HTMLCanvasElement | null = null;

/** A neutral stand-in product (bottle shape) for previews before the seller has a photo. */
function placeholderProduct(): HTMLCanvasElement | null {
  if (silhouette) return silhouette;
  const c = document.createElement('canvas');
  c.width = 200;
  c.height = 520;
  const ctx = c.getContext('2d');
  if (!ctx) return null; // no canvas (blocked or unsupported): previews are skipped, the page still works
  const g = ctx.createLinearGradient(0, 0, 200, 0);
  g.addColorStop(0, '#9aa5ad');
  g.addColorStop(0.45, '#c9d1d6');
  g.addColorStop(1, '#7d878e');
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.roundRect(70, 0, 60, 120, 8);
  ctx.roundRect(10, 100, 180, 420, 40);
  ctx.fill();
  silhouette = c;
  return c;
}

/** A small live render of a template, filled with the seller's brand kit when there is one. */
export function TemplatePreview({
  doc,
  brand,
  price,
  logo,
  width = 240,
}: {
  doc: EditorDocument;
  brand: Brand;
  price?: string;
  logo?: [string, ImageSource] | null;
  width?: number;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const product = placeholderProduct();
    if (!canvas || !product) return;
    const filled = resolveTemplate(doc, brand, { local: 'preview-product' }, price || '1,500');
    const placed = withProduct(
      filled,
      { local: 'preview-product' },
      product.width / product.height,
      aspectValue(filled.aspect),
    );
    const images = new Map<string, ImageSource>([['preview-product', product]]);
    if (logo) images.set(logo[0], logo[1]);
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(canvas.width / aspectValue(doc.aspect));
    let cancelled = false;
    void loadDocumentFonts(placed).then(() => {
      const ctx = canvas.getContext('2d');
      if (!cancelled && ctx) paintDocument(ctx, placed, canvas.width, canvas.height, images);
    });
    return () => {
      cancelled = true;
    };
  }, [doc, brand, price, logo, width]);
  return (
    <canvas
      ref={ref}
      className="w-full rounded-xl bg-white shadow-sm"
      style={{ aspectRatio: `${aspectValue(doc.aspect)}` }}
    />
  );
}
