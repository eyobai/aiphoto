import { describe, expect, it } from 'vitest';
import { CutoutMask, MaskHistory } from './mask';
import { targetSize } from './photo';

const full = (w: number, h: number, v = 255) => new CutoutMask(w, h, new Uint8ClampedArray(w * h).fill(v));

describe('CutoutMask', () => {
  it('rejects a wrong size', () => {
    expect(() => new CutoutMask(2, 2, new Uint8ClampedArray(3))).toThrow();
  });

  it('erase clears the centre and leaves far pixels', () => {
    const m = full(50, 50);
    m.dab({ x: 25, y: 25 }, 6, false);
    expect(m.alpha[25 * 50 + 25]).toBe(0);
    expect(m.alpha[0]).toBe(255);
  });

  it('restore brings pixels back with a soft edge', () => {
    const m = full(50, 50, 0);
    m.dab({ x: 25, y: 25 }, 10, true);
    expect(m.alpha[25 * 50 + 25]).toBe(255);
    const edge = m.alpha[25 * 50 + 34];
    expect(edge).toBeGreaterThan(0);
    expect(edge).toBeLessThan(255);
  });

  it('a fast stroke leaves no gaps between points', () => {
    const m = full(200, 20);
    m.stroke(
      [
        { x: 5, y: 10 },
        { x: 195, y: 10 },
      ],
      4,
      false,
    );
    for (let x = 5; x <= 195; x++) expect(m.alpha[10 * 200 + x]).toBe(0);
  });

  it('bounds and emptiness', () => {
    const m = full(10, 10, 0);
    expect(m.bounds()).toBeNull();
    expect(m.isEmpty).toBe(true);
    m.alpha[3 * 10 + 2] = 255;
    m.alpha[6 * 10 + 7] = 255;
    expect(m.bounds()).toEqual({ left: 2, top: 3, width: 6, height: 4 });
  });

  it('applyTo copies colour pixels unchanged and takes only alpha from the mask', () => {
    const w = 4,
      h = 3;
    const photo = new Uint8ClampedArray(w * h * 4).map((_, i) => (i * 37) % 256);
    const m = full(w, h, 128);
    const out = m.applyTo(photo, { left: 1, top: 1, width: 2, height: 2 });
    for (let y = 0; y < 2; y++)
      for (let x = 0; x < 2; x++) {
        const src = ((1 + y) * w + 1 + x) * 4;
        const dst = (y * 2 + x) * 4;
        expect([...out.subarray(dst, dst + 3)]).toEqual([...photo.subarray(src, src + 3)]);
        expect(out[dst + 3]).toBe(128);
      }
  });

  it('history is bounded and returns copies', () => {
    const h = new MaskHistory(2);
    const m = full(2, 2);
    h.push(m);
    m.alpha[0] = 0;
    h.push(m);
    h.push(m);
    expect(h.pop()!.alpha[0]).toBe(0);
    expect(h.pop()!.alpha[0]).toBe(0);
    expect(h.canUndo).toBe(false);
  });
});

describe('photo size', () => {
  it('limits the long side and never upscales', () => {
    expect(targetSize(4000, 3000, 1600)).toEqual({ w: 1600, h: 1200 });
    expect(targetSize(3000, 4000, 1600)).toEqual({ w: 1200, h: 1600 });
    expect(targetSize(800, 600, 1600)).toEqual({ w: 800, h: 600 });
  });
});
