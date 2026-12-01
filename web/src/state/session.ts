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
import { BRAND_LAYERS, resolveTemplate, withProduct, type Brand } from '../editor/template';

/** A template picked before the photo: applied when the cut-out is placed. */
export interface PendingTemplate {
  slug: string;
  doc: EditorDocument;
  price: string;
}

/** The seller's brand kit, as needed to fill a design. */
export interface BrandContext {
  brand: Brand;
  autoApply: boolean;
  /** [image key, decoded logo] */
  logo: [string, ImageSource] | null;
}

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
  template: PendingTemplate | null;
}

const initial = (): Session => ({
  file: null,
  photo: null,
  mask: null,
  doc: emptyDocument(),
  images: new Map(),
  selectedId: null,
  productAspect: 1,
  template: null,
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

  start(file: File, template: PendingTemplate | null = null): void {
    state = initial();
    set({ file, template, doc: template ? { ...emptyDocument(template.doc.aspect) } : emptyDocument() });
  },

  setCutout(photo: PreparedPhoto, mask: CutoutMask): void {
    set({ photo, mask });
  },

  setMask(mask: CutoutMask): void {
    set({ mask });
  },

  /**
   * Crop the photo to the product, apply the mask and place it on the canvas: into the picked template, or with
   * the brand footer and logo when the brand kit says so. False if the mask is empty.
   */
  commitCutout(brand: BrandContext | null = null): boolean {
    const { photo, mask, template } = state;
    if (!photo || !mask) return false;
    const crop = mask.bounds();
    if (!crop) return false;
    const canvas = canvasFromRgba(mask.applyTo(photo.rgba, crop), crop.width, crop.height);
    const ref: ImageRef = { local: newId('cutout') };
    const productAspect = crop.width / crop.height;
    const images = withImage(ref.local!, canvas);
    const old = productOf(state.doc);
    if (old) images.delete(imageKey(old.image));
    if (brand?.logo) images.set(brand.logo[0], brand.logo[1]);
    const b = brand?.brand ?? { shop_name: '', telegram: '', phone: '', colors: [] };

    let doc: EditorDocument;
    if (template) {
      const filled = resolveTemplate(template.doc, b, ref, template.price);
      doc = withProduct(filled, ref, productAspect, aspectValue(filled.aspect));
    } else {
      const layer = placeProduct(ref, productAspect, aspectValue(state.doc.aspect));
      const others = state.doc.layers.filter((l) => l.type !== 'product');
      const extras =
        brand?.autoApply && !old && others.length === 0
          ? resolveTemplate({ ...state.doc, layers: BRAND_LAYERS }, b).layers
          : others;
      doc = { ...state.doc, layers: [layer, ...extras] };
    }
    set({ doc, images, selectedId: null, productAspect });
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
