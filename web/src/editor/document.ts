/**
 * The editor document: a background plus an ordered list of layers (bottom to top).
 *
 * This JSON shape is shared with the backend (templates, batch rendering) and the Android app. Coordinates are
 * resolution-independent so one document renders at every export size:
 *  - `x`, `y`: centre of the layer as fractions of canvas width / height (0..1)
 *  - `width` (images) and `size` (text): fractions of the canvas width
 *  - `rotation`: radians, clockwise
 */
export const DOCUMENT_VERSION = 1;

/** Where an image comes from. `key` identifies the decoded image in the editor's image cache. */
export interface ImageRef {
  asset_id?: string;
  url?: string;
  local?: string;
  /** Templates: the seller's brand logo, filled in from the brand kit. */
  brand?: 'logo';
  /** Templates: where the product photo goes. */
  placeholder?: 'product';
}

export const imageKey = (ref: ImageRef): string =>
  ref.asset_id ?? ref.local ?? ref.url ?? ref.brand ?? ref.placeholder ?? '';

export type Background =
  | { type: 'solid'; colors: [string] }
  | { type: 'linear'; colors: [string, string]; angle: number } // 0 = left->right, 90 = top->bottom
  | { type: 'radial'; colors: [string, string] }
  | { type: 'image'; image: ImageRef }
  /** Batch jobs only: an AI scene the server generates once per export shape. */
  | { type: 'scene'; preset?: string | null; prompt?: string | null; seed: number };

export type ShadowMode = 'none' | 'contact' | 'soft';
export type TextAlign = 'left' | 'center' | 'right';

interface LayerBase {
  id: string;
  x: number;
  y: number;
  rotation: number;
}

export interface ProductLayer extends LayerBase {
  type: 'product';
  image: ImageRef;
  width: number;
  shadow: ShadowMode;
}

export interface TextLayer extends LayerBase {
  type: 'text';
  text: string;
  font: string;
  bold: boolean;
  size: number;
  color: string;
  /** Optional pill behind the text (price tags, SALE badges). */
  background?: string;
  align: TextAlign;
}

export interface LogoLayer extends LayerBase {
  type: 'logo';
  image: ImageRef;
  width: number;
}

export type Layer = ProductLayer | TextLayer | LogoLayer;

export interface EditorDocument {
  version: number;
  aspect: string; // e.g. "4:5"
  background: Background;
  layers: Layer[];
  /** Templates only: fallback brand colours for "@primary" / "@secondary". */
  defaults?: { primary?: string; secondary?: string };
}

export const WHITE: Background = { type: 'solid', colors: ['#FFFFFF'] };

export function aspectValue(aspect: string): number {
  const [w, h] = aspect.split(':').map(Number);
  if (!w || !h) throw new Error(`bad aspect ${aspect}`);
  return w / h;
}

export function emptyDocument(aspect = '4:5'): EditorDocument {
  return { version: DOCUMENT_VERSION, aspect, background: WHITE, layers: [] };
}

export const productOf = (doc: EditorDocument): ProductLayer | undefined =>
  doc.layers.find((l): l is ProductLayer => l.type === 'product');

export function replaceLayer(doc: EditorDocument, layer: Layer): EditorDocument {
  return { ...doc, layers: doc.layers.map((l) => (l.id === layer.id ? layer : l)) };
}

export function removeLayer(doc: EditorDocument, id: string): EditorDocument {
  return { ...doc, layers: doc.layers.filter((l) => l.id !== id) };
}

/** Pinch: change a layer's size by `factor`, within sensible limits. */
export function scaleLayer<L extends Layer>(layer: L, factor: number): L {
  switch (layer.type) {
    case 'text':
      return { ...layer, size: clamp(layer.size * factor, 0.015, 0.4) };
    case 'product':
      return { ...layer, width: clamp(layer.width * factor, 0.05, 2) };
    case 'logo':
      return { ...layer, width: clamp(layer.width * factor, 0.03, 1) };
  }
}

export const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));

/**
 * Default product placement, the same rule as the backend's "floor" placement: fit the product inside a box of
 * 0.72 x 0.62 of the canvas and stand it on a line at 86% of the height (AI scenes leave an empty surface there).
 */
export function placeProduct(image: ImageRef, productAspect: number, canvasAspect: number): ProductLayer {
  const width = Math.min(0.72, (0.62 * productAspect) / canvasAspect);
  const heightFraction = (width * canvasAspect) / productAspect;
  return {
    id: 'product',
    type: 'product',
    x: 0.5,
    y: 0.86 - heightFraction / 2,
    rotation: 0,
    image,
    width,
    shadow: 'contact',
  };
}

const HEX = /^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/;
const BRAND_COLOR = /^@(primary|secondary)$/;

/** Validate a document from JSON (templates come from the server and may be newer than this app). */
export function parseDocument(json: unknown): EditorDocument {
  const d = json as Partial<EditorDocument>;
  if (!d || typeof d !== 'object') throw new Error('not a document');
  const version = d.version ?? 1;
  if (version > DOCUMENT_VERSION) throw new Error(`document version ${version} is newer than this app`);
  if (typeof d.aspect !== 'string') throw new Error('missing aspect');
  aspectValue(d.aspect);
  const bg = d.background;
  if (!bg || !['solid', 'linear', 'radial', 'image', 'scene'].includes(bg.type))
    throw new Error('bad background');
  if ('colors' in bg && !bg.colors.every((c) => HEX.test(c) || BRAND_COLOR.test(c)))
    throw new Error('bad colour');
  const layers = (d.layers ?? []).map((l) => {
    if (!['product', 'text', 'logo'].includes(l.type)) throw new Error(`unknown layer type ${l.type}`);
    if (![l.x, l.y].every(Number.isFinite)) throw new Error('bad position');
    return { ...l, rotation: l.rotation ?? 0 } as Layer;
  });
  return {
    version: DOCUMENT_VERSION,
    aspect: d.aspect,
    background: bg,
    layers,
    ...(d.defaults ? { defaults: d.defaults } : {}),
  };
}
