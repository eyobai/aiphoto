import { useSyncExternalStore } from 'react';
import { CutoutMask } from '../cutout/mask';
import { canvasFromRgba, type PreparedPhoto } from '../cutout/photo';
import {
  aspectValue,
  emptyDocument,
  imageKey,
  placeProduct,
  productOf,
  removeLayer,
  replaceLayer,
  type Background,
  type EditorDocument,
  type ImageRef,
  type Layer,
  type TextLayer,
} from '../editor/document';
import type { ImageSource } from '../editor/renderer';

/**
 * The photo being worked on: the original pixels, the cut-out mask, the design document and the decoded images it
 * uses. One at a time; kept in memory only (a reload starts over).
 */
export interface Session {
  file: File | null;
  photo: PreparedPhoto | null;
  mask: CutoutMask | null;
  doc: EditorDocument;
  images: ReadonlyMap<string, ImageSource>;
  selectedId: string | null;
  /** Width / height of the product image (for the marketplace export). */
  productAspect: number;
}

const initial = (): Session => ({
  file: null,
  photo: null,
  mask: null,
  doc: emptyDocument(),
  images: new Map(),
  selectedId: null,
  productAspect: 1,
});

let state: Session = initial();
const listeners = new Set<() => void>();
let counter = 0;
const newId = (prefix: string) => `${prefix}-${Date.now().toString(36)}-${(counter++).toString(36)}`;

function set(next: Partial<Session>): void {
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

function withImage(key: string, img: ImageSource): Map<string, ImageSource> {
  const images = new Map(state.images);
  images.set(key, img);
  return images;
}

export const session = {
  get: (): Session => state,
  subscribe(l: () => void): () => void {
    listeners.add(l);
    return () => listeners.delete(l);
  },

  start(file: File): void {
    state = initial();
    set({ file });
  },

  setCutout(photo: PreparedPhoto, mask: CutoutMask): void {
    set({ photo, mask });
  },

  setMask(mask: CutoutMask): void {
    set({ mask });
  },

  /** Crop the photo to the product, apply the mask and place it on the canvas. False if the mask is empty. */
  commitCutout(): boolean {
    const { photo, mask } = state;
    if (!photo || !mask) return false;
    const crop = mask.bounds();
    if (!crop) return false;
    const canvas = canvasFromRgba(mask.applyTo(photo.rgba, crop), crop.width, crop.height);
    const ref: ImageRef = { local: newId('cutout') };
    const productAspect = crop.width / crop.height;
    const layer = placeProduct(ref, productAspect, aspectValue(state.doc.aspect));
    const others = state.doc.layers.filter((l) => l.type !== 'product');
    const images = withImage(ref.local!, canvas);
    const old = productOf(state.doc);
    if (old) images.delete(imageKey(old.image));
    set({ doc: { ...state.doc, layers: [layer, ...others] }, images, selectedId: null, productAspect });
    return true;
  },

  setAspect(aspect: string): void {
    const product = productOf(state.doc);
    let layers = state.doc.layers;
    if (product) {
      // Re-place the product so it stays on the floor line at the new shape.
      const placed = placeProduct(product.image, state.productAspect, aspectValue(aspect));
      layers = layers.map((l) => (l.type === 'product' ? { ...placed, shadow: l.shadow } : l));
    }
    set({ doc: { ...state.doc, aspect, layers } });
  },

  setBackground(background: Background): void {
    set({ doc: { ...state.doc, background } });
  },

  setBackgroundImage(ref: ImageRef, img: ImageSource): void {
    set({
      doc: { ...state.doc, background: { type: 'image', image: ref } },
      images: withImage(imageKey(ref), img),
    });
  },

  select(id: string | null): void {
    if (id !== state.selectedId) set({ selectedId: id });
  },

  updateLayer(layer: Layer): void {
    set({ doc: replaceLayer(state.doc, layer) });
  },

  removeSelected(): void {
    if (state.selectedId) set({ doc: removeLayer(state.doc, state.selectedId), selectedId: null });
  },

  addText(text: string, style: Partial<TextLayer> = {}): TextLayer {
    const layer: TextLayer = {
      id: newId('text'),
      type: 'text',
      x: 0.5,
      y: 0.12,
      rotation: 0,
      text,
      font: 'NotoSansEthiopic',
      bold: true,
      size: 0.075,
      color: '#111111',
      align: 'center',
      ...style,
    };
    set({ doc: { ...state.doc, layers: [...state.doc.layers, layer] }, selectedId: layer.id });
    return layer;
  },

  addLogo(img: ImageSource): void {
    const ref: ImageRef = { local: newId('logo') };
    const id = newId('logo');
    set({
      doc: {
        ...state.doc,
        layers: [
          ...state.doc.layers,
          { id, type: 'logo', x: 0.84, y: 0.09, rotation: 0, image: ref, width: 0.2 },
        ],
      },
      images: withImage(ref.local!, img),
      selectedId: id,
    });
  },

  /** For tests. */
  reset(): void {
    state = initial();
    listeners.forEach((l) => l());
  },
};

export function useSession(): Session {
  return useSyncExternalStore(session.subscribe, session.get);
}
