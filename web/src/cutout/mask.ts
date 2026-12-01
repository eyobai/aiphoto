/**
 * An 8-bit alpha mask (0 = background, 255 = product) the size of the photo, edited by the touch-up brush:
 * erase lowers alpha, restore raises it, with a soft edge so strokes don't look cut with scissors.
 */
export interface Point {
  x: number;
  y: number;
}

export interface Rect {
  left: number;
  top: number;
  width: number;
  height: number;
}

export class CutoutMask {
  readonly width: number;
  readonly height: number;
  readonly alpha: Uint8ClampedArray;

  constructor(width: number, height: number, alpha: Uint8ClampedArray) {
    if (alpha.length !== width * height)
      throw new Error(`mask is ${alpha.length} bytes, expected ${width * height}`);
    this.width = width;
    this.height = height;
    this.alpha = alpha;
  }

  /** Alpha channel of RGBA pixels (e.g. a server cut-out read through a canvas). */
  static fromRgba(width: number, height: number, rgba: Uint8ClampedArray): CutoutMask {
    const a = new Uint8ClampedArray(width * height);
    for (let i = 0; i < a.length; i++) a[i] = rgba[i * 4 + 3];
    return new CutoutMask(width, height, a);
  }

  copy(): CutoutMask {
    return new CutoutMask(this.width, this.height, new Uint8ClampedArray(this.alpha));
  }

  get isEmpty(): boolean {
    return !this.alpha.some((v) => v > 8);
  }

  /** A soft round brush dab at `c` (mask pixels). */
  dab(c: Point, radius: number, restore: boolean, hardness = 0.7): void {
    const r = Math.max(1, radius);
    const x0 = Math.max(0, Math.floor(c.x - r));
    const x1 = Math.min(this.width - 1, Math.ceil(c.x + r));
    const y0 = Math.max(0, Math.floor(c.y - r));
    const y1 = Math.min(this.height - 1, Math.ceil(c.y + r));
    const inner = r * hardness;
    for (let y = y0; y <= y1; y++) {
      const dy = y + 0.5 - c.y;
      const row = y * this.width;
      for (let x = x0; x <= x1; x++) {
        const dx = x + 0.5 - c.x;
        const d = Math.sqrt(dx * dx + dy * dy);
        if (d > r) continue;
        const strength = d <= inner ? 1 : 1 - (d - inner) / (r - inner);
        const i = row + x;
        this.alpha[i] = restore
          ? Math.max(this.alpha[i], Math.round(255 * strength))
          : Math.min(this.alpha[i], Math.round(255 * (1 - strength)));
      }
    }
  }

  /** Dabs along a stroke, close enough together that fast finger movement leaves no gaps. */
  stroke(points: readonly Point[], radius: number, restore: boolean): void {
    if (!points.length) return;
    this.dab(points[0], radius, restore);
    const step = Math.max(1, radius * 0.35);
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1];
      const b = points[i];
      const n = Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / step);
      for (let k = 1; k <= n; k++) {
        this.dab({ x: a.x + ((b.x - a.x) * k) / n, y: a.y + ((b.y - a.y) * k) / n }, radius, restore);
      }
    }
  }

  /** Smallest rectangle containing the product, or null if the mask is empty. */
  bounds(threshold = 8): Rect | null {
    let minX = this.width;
    let minY = this.height;
    let maxX = -1;
    let maxY = -1;
    for (let y = 0; y < this.height; y++) {
      const row = y * this.width;
      for (let x = 0; x < this.width; x++) {
        if (this.alpha[row + x] > threshold) {
          if (x < minX) minX = x;
          if (x > maxX) maxX = x;
          if (y < minY) minY = y;
          if (y > maxY) maxY = y;
        }
      }
    }
    return maxX < 0 ? null : { left: minX, top: minY, width: maxX - minX + 1, height: maxY - minY + 1 };
  }

  /**
   * Photo RGBA + this mask -> RGBA cut-out cropped to `crop`. The colour pixels are copied unchanged; only the alpha
   * comes from the mask (the product's pixels are never altered).
   */
  applyTo(photoRgba: Uint8ClampedArray, crop: Rect): Uint8ClampedArray {
    const out = new Uint8ClampedArray(crop.width * crop.height * 4);
    for (let y = 0; y < crop.height; y++) {
      const srcRow = ((crop.top + y) * this.width + crop.left) * 4;
      out.set(photoRgba.subarray(srcRow, srcRow + crop.width * 4), y * crop.width * 4);
      const maskRow = (crop.top + y) * this.width + crop.left;
      for (let x = 0; x < crop.width; x++) out[(y * crop.width + x) * 4 + 3] = this.alpha[maskRow + x];
    }
    return out;
  }
}

/** Bounded undo history (a mask is ~2 MB at 1600x1200). */
export class MaskHistory {
  private readonly stack: CutoutMask[] = [];
  private readonly limit: number;

  constructor(limit = 8) {
    this.limit = limit;
  }

  get canUndo(): boolean {
    return this.stack.length > 0;
  }

  push(mask: CutoutMask): void {
    this.stack.push(mask.copy());
    if (this.stack.length > this.limit) this.stack.shift();
  }

  pop(): CutoutMask | undefined {
    return this.stack.pop();
  }
}
