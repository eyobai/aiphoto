/**
 * Draws an EditorDocument on a 2D canvas at any size. The on-screen editor and the export use this same code, so
 * what the seller sees is exactly what gets saved. Uses only canvas features every current mobile browser has
 * (no ctx.filter, which Safari lacks): shadows are gradients and canvas shadows.
 */
import { imageKey, type Background, type EditorDocument, type Layer, type TextLayer } from './document';

export type ImageSource = HTMLCanvasElement | ImageBitmap | HTMLImageElement | OffscreenCanvas;
export type Images = ReadonlyMap<string, ImageSource>;
type Ctx = CanvasRenderingContext2D;

/** Ge'ez first so Amharic always renders, Latin second. */
export const FONT_FALLBACK = '"NotoSansEthiopic", "NotoSans", sans-serif';

export const EDITOR_FONTS: readonly { family: string; label: string }[] = [
  { family: 'NotoSansEthiopic', label: 'Noto Sans Ethiopic' },
  { family: 'NotoSerifEthiopic', label: 'Noto Serif Ethiopic' },
  { family: 'AbyssinicaSIL', label: 'Abyssinica SIL' },
  { family: 'NotoSans', label: 'Noto Sans' },
  { family: 'BebasNeue', label: 'Bebas Neue' },
];

export interface Geometry {
  layer: Layer;
  cx: number;
  cy: number;
  w: number;
  h: number;
  rotation: number;
  lines?: string[];
  lineHeight?: number;
  padX?: number;
  padY?: number;
  /** Text over an image background: draw a contrasting halo. */
  halo?: boolean;
}

/** Relative luminance (0..1) of a #RRGGBB or #AARRGGBB colour. */
export function luminance(hex: string): number {
  const h = hex.replace('#', '').slice(-6);
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
}

const sizeOf = (img: ImageSource): { w: number; h: number } =>
  'naturalWidth' in img ? { w: img.naturalWidth, h: img.naturalHeight } : { w: img.width, h: img.height };

export const fontFor = (t: TextLayer, px: number): string =>
  `${t.bold ? 700 : 400} ${px}px "${t.font}", ${FONT_FALLBACK}`;

/** Greedy word wrap; also breaks inside very long words. Explicit newlines are kept. */
export function wrapText(ctx: Pick<Ctx, 'measureText'>, text: string, maxWidth: number): string[] {
  const out: string[] = [];
  for (const paragraph of text.split('\n')) {
    let line = '';
    for (const word of paragraph.split(/\s+/).filter(Boolean)) {
      const candidate = line ? `${line} ${word}` : word;
      if (ctx.measureText(candidate).width <= maxWidth || !line) {
        line = candidate;
      } else {
        out.push(line);
        line = word;
      }
      while (ctx.measureText(line).width > maxWidth && line.length > 1) {
        let cut = line.length - 1;
        while (cut > 1 && ctx.measureText(line.slice(0, cut)).width > maxWidth) cut--;
        out.push(line.slice(0, cut));
        line = line.slice(cut);
      }
    }
    out.push(line);
  }
  return out;
}

export function geometryOf(ctx: Ctx, layer: Layer, W: number, H: number, images: Images): Geometry | null {
  const cx = layer.x * W;
  const cy = layer.y * H;
  if (layer.type === 'text') {
    const px = layer.size * W;
    ctx.font = fontFor(layer, px);
    const lines = wrapText(ctx, layer.text, W * 0.92);
    const lineHeight = px * 1.2;
    const textW = Math.max(...lines.map((l) => ctx.measureText(l).width), 1);
    const padX = layer.background ? px * 0.45 : 0;
    const padY = layer.background ? px * 0.2 : 0;
    return {
      layer,
      cx,
      cy,
      w: textW + 2 * padX,
      h: lines.length * lineHeight + 2 * padY,
      rotation: layer.rotation,
      lines,
      lineHeight,
      padX,
      padY,
    };
  }
  const img = images.get(imageKey(layer.image));
  if (!img) return null;
  const { w, h } = sizeOf(img);
  const width = layer.width * W;
  return { layer, cx, cy, w: width, h: (width * h) / w, rotation: layer.rotation };
}

/** Is (px, py) inside the rotated layer box, with `slop` extra pixels around small layers? */
export function hitTest(g: Geometry, px: number, py: number, slop = 12): boolean {
  const dx = px - g.cx;
  const dy = py - g.cy;
  const c = Math.cos(-g.rotation);
  const s = Math.sin(-g.rotation);
  const lx = dx * c - dy * s;
  const ly = dx * s + dy * c;
  return Math.abs(lx) <= g.w / 2 + slop && Math.abs(ly) <= g.h / 2 + slop;
}

export function paintBackground(ctx: Ctx, bg: Background, W: number, H: number, images: Images): void {
  switch (bg.type) {
    case 'solid':
      ctx.fillStyle = bg.colors[0];
      ctx.fillRect(0, 0, W, H);
      return;
    case 'linear': {
      const a = (bg.angle * Math.PI) / 180;
      const dx = Math.cos(a);
      const dy = Math.sin(a);
      const half = Math.abs((W / 2) * dx) + Math.abs((H / 2) * dy);
      const g = ctx.createLinearGradient(
        W / 2 - dx * half,
        H / 2 - dy * half,
        W / 2 + dx * half,
        H / 2 + dy * half,
      );
      g.addColorStop(0, bg.colors[0]);
      g.addColorStop(1, bg.colors[1]);
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);
      return;
    }
    case 'radial': {
      const g = ctx.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, Math.hypot(W / 2, H / 2));
      g.addColorStop(0, bg.colors[0]);
      g.addColorStop(1, bg.colors[1]);
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);
      return;
    }
    case 'scene':
      // Generated on the server for batch jobs; previews show a neutral backdrop.
      ctx.fillStyle = '#E9E4DA';
      ctx.fillRect(0, 0, W, H);
      return;
    case 'image': {
      const img = images.get(imageKey(bg.image));
      if (!img) {
        ctx.fillStyle = '#EFEFEF';
        ctx.fillRect(0, 0, W, H);
        return;
      }
      // Cover-fit, centred: never stretched (same as the backend).
      const { w, h } = sizeOf(img);
      const s = Math.max(W / w, H / h);
      const sw = W / s;
      const sh = H / s;
      ctx.drawImage(img, (w - sw) / 2, (h - sh) / 2, sw, sh, 0, 0, W, H);
    }
  }
}

/** A soft dark ellipse where the product meets the surface, plus a tighter core. */
function contactShadow(ctx: Ctx, w: number, h: number): void {
  const ellipse = (rx: number, ry: number, cy: number, alpha: number) => {
    ctx.save();
    ctx.translate(0, cy);
    ctx.scale(1, ry / rx);
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
    g.addColorStop(0, `rgba(0,0,0,${alpha})`);
    g.addColorStop(0.55, `rgba(0,0,0,${alpha * 0.55})`);
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  };
  ellipse(w * 0.55, Math.max(6, h * 0.07), h / 2 - h * 0.01, 0.38);
  ellipse(w * 0.4, Math.max(3, h * 0.022), h / 2 - h * 0.003, 0.35);
}

function drawLayer(ctx: Ctx, g: Geometry, images: Images): void {
  const { layer, w, h } = g;
  ctx.save();
  ctx.translate(g.cx, g.cy);
  ctx.rotate(g.rotation);
  switch (layer.type) {
    case 'product': {
      const img = images.get(imageKey(layer.image))!;
      if (layer.shadow === 'contact') contactShadow(ctx, w, h);
      if (layer.shadow === 'soft') {
        // Canvas shadows follow the image's alpha: a silhouette shadow without ctx.filter.
        const size = Math.max(w, h);
        ctx.shadowColor = 'rgba(0,0,0,0.32)';
        ctx.shadowBlur = size * 0.06;
        ctx.shadowOffsetX = size * 0.015;
        ctx.shadowOffsetY = size * 0.03;
      }
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(img, -w / 2, -h / 2, w, h);
      break;
    }
    case 'logo':
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(images.get(imageKey(layer.image))!, -w / 2, -h / 2, w, h);
      break;
    case 'text': {
      if (layer.background) {
        ctx.fillStyle = layer.background;
        ctx.beginPath();
        ctx.roundRect(-w / 2, -h / 2, w, h, h * 0.3);
        ctx.fill();
      }
      ctx.font = fontFor(layer, g.lineHeight! / 1.2);
      ctx.fillStyle = layer.color;
      if (g.halo && !layer.background) {
        // Over a photo (AI scene) a fixed text colour can vanish: a soft contrasting halo, as on the server.
        ctx.shadowColor = luminance(layer.color) < 0.5 ? 'rgba(255,255,255,0.85)' : 'rgba(0,0,0,0.7)';
        ctx.shadowBlur = (g.lineHeight! / 1.2) * 0.3;
      }
      ctx.textBaseline = 'middle';
      ctx.textAlign = layer.align;
      const x = layer.align === 'left' ? -w / 2 + g.padX! : layer.align === 'right' ? w / 2 - g.padX! : 0;
      g.lines!.forEach((line, i) => {
        ctx.fillText(line, x, -h / 2 + g.padY! + g.lineHeight! * (i + 0.5));
      });
    }
  }
  ctx.restore();
}

/** Average luminance (0..1) of a region; 0.5 if the canvas cannot be read. */
export function cornerLuminance(ctx: Ctx, x: number, y: number, w: number, h: number): number {
  try {
    const d = ctx.getImageData(
      Math.max(0, Math.floor(x)),
      Math.max(0, Math.floor(y)),
      Math.max(1, Math.ceil(w)),
      Math.max(1, Math.ceil(h)),
    ).data;
    let sum = 0;
    for (let i = 0; i < d.length; i += 4) sum += 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
    return sum / (d.length / 4) / 255;
  } catch {
    return 0.5;
  }
}

function watermark(ctx: Ctx, text: string, W: number, H: number): void {
  const px = Math.round(W * 0.028);
  ctx.save();
  ctx.font = `700 ${px}px "NotoSans", ${FONT_FALLBACK}`;
  ctx.textAlign = 'right';
  ctx.textBaseline = 'bottom';
  const x = W - W * 0.03;
  const y = H - W * 0.03;
  // Dark text on a light corner (e.g. the white marketplace format), light text otherwise.
  const light =
    cornerLuminance(ctx, x - ctx.measureText(text).width, y - px, ctx.measureText(text).width, px) > 0.6;
  ctx.shadowColor = light ? 'rgba(255,255,255,0.6)' : 'rgba(0,0,0,0.45)';
  ctx.shadowBlur = px * 0.3;
  ctx.fillStyle = light ? 'rgba(0,0,0,0.55)' : 'rgba(255,255,255,0.85)';
  ctx.fillText(text, x, y);
  ctx.restore();
}

export interface PaintOptions {
  watermark?: string;
  selectedId?: string | null;
}

export function paintDocument(
  ctx: Ctx,
  doc: EditorDocument,
  W: number,
  H: number,
  images: Images,
  opts: PaintOptions = {},
): void {
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, 0, W, H);
  ctx.clip();
  paintBackground(ctx, doc.background, W, H, images);
  let selected: Geometry | null = null;
  for (const layer of doc.layers) {
    const g = geometryOf(ctx, layer, W, H, images);
    if (!g) continue;
    g.halo = doc.background.type === 'image';
    drawLayer(ctx, g, images);
    if (layer.id === opts.selectedId) selected = g;
  }
  if (opts.watermark) watermark(ctx, opts.watermark, W, H);
  if (selected) {
    ctx.save();
    ctx.translate(selected.cx, selected.cy);
    ctx.rotate(selected.rotation);
    ctx.strokeStyle = '#0e7c5a';
    ctx.lineWidth = Math.max(2, W / 300);
    ctx.setLineDash([W / 80, W / 120]);
    ctx.strokeRect(-selected.w / 2 - 4, -selected.h / 2 - 4, selected.w + 8, selected.h + 8);
    ctx.restore();
  }
  ctx.restore();
}

/** Make sure the fonts the document uses are loaded before drawing (canvas does not wait for them). */
export async function loadDocumentFonts(doc: EditorDocument): Promise<void> {
  if (typeof document === 'undefined' || !document.fonts) return;
  const wanted = new Set<string>(['400 16px "NotoSans"', '700 16px "NotoSans"']);
  for (const l of doc.layers) {
    if (l.type === 'text') {
      wanted.add(`${l.bold ? 700 : 400} 16px "${l.font}"`);
      wanted.add(`${l.bold ? 700 : 400} 16px "NotoSansEthiopic"`);
    }
  }
  await Promise.all([...wanted].map((f) => document.fonts.load(f, 'Aአ').catch(() => [])));
}

/** Render to a new canvas of exactly width x height pixels. */
export async function renderToCanvas(
  doc: EditorDocument,
  images: Images,
  width: number,
  height: number,
  opts: PaintOptions = {},
): Promise<HTMLCanvasElement> {
  await loadDocumentFonts(doc);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('canvas 2D not available');
  paintDocument(ctx, doc, width, height, images, opts);
  return canvas;
}

export function canvasToJpeg(canvas: HTMLCanvasElement, quality = 0.9): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('encode failed'))), 'image/jpeg', quality),
  );
}
