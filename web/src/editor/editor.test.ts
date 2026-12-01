import { describe, expect, it } from 'vitest';
import {
  emptyDocument,
  parseDocument,
  placeProduct,
  scaleLayer,
  type EditorDocument,
  type TextLayer,
} from './document';
import { adaptToAspect, documentForPreset, EXPORT_PRESETS, marketplaceDocument } from './presets';
import { hitTest, wrapText, type Geometry } from './renderer';

const product = placeProduct({ local: 'p' }, 0.75, 4 / 5);
const text: TextLayer = {
  id: 't',
  type: 'text',
  x: 0.5,
  y: 0.1,
  rotation: 0,
  text: 'ቅናሽ',
  font: 'NotoSansEthiopic',
  bold: true,
  size: 0.08,
  color: '#111111',
  align: 'center',
};
const doc: EditorDocument = { ...emptyDocument('4:5'), layers: [product, text] };

describe('placeProduct (same rule as the backend floor placement)', () => {
  it('fits the box and stands on the floor line', () => {
    const p = placeProduct({ local: 'x' }, 0.75, 4 / 5); // portrait product on a 4:5 canvas
    const heightFraction = (p.width * (4 / 5)) / 0.75;
    expect(p.width).toBeLessThanOrEqual(0.72);
    expect(heightFraction).toBeLessThanOrEqual(0.62 + 1e-9);
    expect(p.y + heightFraction / 2).toBeCloseTo(0.86);
    expect(p.x).toBe(0.5);
  });

  it('limits a wide product by width', () => {
    expect(placeProduct({ local: 'x' }, 3, 1).width).toBeCloseTo(0.72);
  });
});

describe('export presets', () => {
  it('match the backend sizes', () => {
    expect(EXPORT_PRESETS.map((p) => [p.slug, p.width, p.height])).toEqual([
      ['instagram_square', 1080, 1080],
      ['instagram_portrait', 1080, 1350],
      ['story', 1080, 1920],
      ['telegram', 1024, 1280],
      ['marketplace_white', 2000, 2000],
    ]);
  });

  it('keeps a design unchanged when the target is taller', () => {
    expect(adaptToAspect(doc, 9 / 16)).toBe(doc);
  });

  it('shrinks sizes when the target is relatively shorter, keeping the share of the height', () => {
    const tall: EditorDocument = { ...doc, aspect: '9:16' };
    const square = adaptToAspect(tall, 1);
    const f = 9 / 16;
    expect((square.layers[0] as typeof product).width).toBeCloseTo(product.width * f);
    expect((square.layers[1] as TextLayer).size).toBeCloseTo(text.size * f);
    expect(square.layers[0].x).toBe(product.x); // positions carry over
  });

  it('marketplace: product only, centred, 85%, white, no shadow', () => {
    const m = marketplaceDocument(doc, 0.75);
    expect(m.background).toEqual({ type: 'solid', colors: ['#FFFFFF'] });
    expect(m.layers).toHaveLength(1);
    expect(m.layers[0]).toMatchObject({ type: 'product', x: 0.5, y: 0.5, shadow: 'none', rotation: 0 });
    expect((m.layers[0] as typeof product).width).toBeCloseTo(0.85 * 0.75);
    expect(documentForPreset(doc, EXPORT_PRESETS[4], 0.75)).toEqual(m);
  });
});

describe('document JSON', () => {
  it('round-trips', () => {
    expect(parseDocument(JSON.parse(JSON.stringify(doc)))).toEqual(doc);
  });

  it.each([
    [{ ...doc, version: 99 }, /newer/],
    [{ ...doc, aspect: 'wide' }, /aspect/],
    [{ ...doc, background: { type: 'solid', colors: ['red'] } }, /colour/],
    [{ ...doc, layers: [{ ...text, type: 'video' }] }, /unknown layer/],
  ])('rejects bad input %#', (bad, message) => {
    expect(() => parseDocument(bad)).toThrow(message);
  });

  it('clamps pinch scaling', () => {
    expect(scaleLayer(text, 100).size).toBe(0.4);
    expect(scaleLayer(product, 0.001).width).toBe(0.05);
  });
});

describe('text layout and hit testing', () => {
  const measure = { measureText: (s: string) => ({ width: s.length * 10 }) as TextMetrics };

  it('wraps on spaces and keeps explicit new lines', () => {
    expect(wrapText(measure, 'aaa bbb ccc', 75)).toEqual(['aaa bbb', 'ccc']);
    expect(wrapText(measure, 'a\nb', 1000)).toEqual(['a', 'b']);
  });

  it('breaks a word longer than the line', () => {
    expect(wrapText(measure, 'abcdefghij', 40)).toEqual(['abcd', 'efgh', 'ij']);
  });

  it('hit-tests a rotated box', () => {
    const g: Geometry = { layer: text, cx: 100, cy: 100, w: 100, h: 20, rotation: Math.PI / 2 };
    expect(hitTest(g, 100, 145, 0)).toBe(true); // along the rotated long side
    expect(hitTest(g, 145, 100, 0)).toBe(false);
  });
});
