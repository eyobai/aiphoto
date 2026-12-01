import { config } from '../config';

/**
 * A photo ready for cut-out: upright (EXIF rotation applied by the browser), at most `maxPhotoSide` px, as a JPEG
 * (what we upload: ~200-400 KB instead of 3-6 MB from a phone camera) and as RGBA pixels (for the mask and export).
 */
export interface PreparedPhoto {
  jpeg: Blob;
  width: number;
  height: number;
  rgba: Uint8ClampedArray;
}

export function targetSize(
  width: number,
  height: number,
  maxSide = config.maxPhotoSide,
): { w: number; h: number } {
  const scale = Math.min(1, maxSide / Math.max(width, height));
  return { w: Math.max(1, Math.round(width * scale)), h: Math.max(1, Math.round(height * scale)) };
}

export async function preparePhoto(file: Blob): Promise<PreparedPhoto> {
  // createImageBitmap applies the EXIF orientation; resizing here avoids holding a 12 MP canvas.
  const probe = await createImageBitmap(file, { imageOrientation: 'from-image' });
  const { w, h } = targetSize(probe.width, probe.height);
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) throw new Error('canvas 2D not available');
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(probe, 0, 0, w, h);
  probe.close();
  const jpeg = await new Promise<Blob>((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('encode failed'))), 'image/jpeg', 0.88),
  );
  const rgba = ctx.getImageData(0, 0, w, h).data;
  canvas.width = canvas.height = 0; // free the backing store early on low-memory phones
  return { jpeg, width: w, height: h, rgba };
}

/** RGBA pixels of any image blob, scaled to w x h. */
export async function readPixels(blob: Blob, w: number, h: number): Promise<Uint8ClampedArray> {
  const bmp = await createImageBitmap(blob);
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!;
  ctx.drawImage(bmp, 0, 0, w, h);
  bmp.close();
  return ctx.getImageData(0, 0, w, h).data;
}

/** A canvas holding RGBA pixels: usable directly as an image by the renderer. */
export function canvasFromRgba(rgba: Uint8ClampedArray, w: number, h: number): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  canvas.getContext('2d')!.putImageData(new ImageData(new Uint8ClampedArray(rgba), w, h), 0, 0);
  return canvas;
}

/** Upright, resized JPEG only (no pixel copy kept): for batch uploads of many photos on a low-memory phone. */
export async function compressPhoto(file: Blob): Promise<Blob> {
  const probe = await createImageBitmap(file, { imageOrientation: 'from-image' });
  const { w, h } = targetSize(probe.width, probe.height);
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('canvas 2D not available');
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(probe, 0, 0, w, h);
  probe.close();
  const blob = await new Promise<Blob>((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('encode failed'))), 'image/jpeg', 0.88),
  );
  canvas.width = canvas.height = 0;
  return blob;
}
