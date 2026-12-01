import { describe, expect, it } from 'vitest';
import { mergeTemplates } from '../api/templates';
import { sceneCredits } from '../lib/batch';
import { mapLimit } from '../lib/pool';
import type { EditorDocument, LogoLayer, ProductLayer, TextLayer } from './document';
import { EMPTY_BRAND, fillText, resolveTemplate, usesPrice, withProduct, type Brand } from './template';

// Same fixture and expectations as backend/tests/unit/test_templates_render.py: the two resolvers must agree.
const BRAND: Brand = {
  shop_name: 'Abeba Shop',
  telegram: 'abebashop',
  phone: '0911 234 567',
  colors: ['#112233'],
  logo: { local: 'logo' },
};
const doc: EditorDocument = {
  version: 1,
  aspect: '4:5',
  background: { type: 'linear', colors: ['@primary', '#FFFFFF'], angle: 90 },
  defaults: { secondary: '#F7B801' },
  layers: [
    {
      id: 'product',
      type: 'product',
      x: 0.5,
      y: 0.55,
      rotation: 0,
      width: 0.6,
      image: { placeholder: 'product' },
      shadow: 'soft',
    },
    {
      id: 'h',
      type: 'text',
      x: 0.5,
      y: 0.1,
      rotation: 0,
      text: '{{price}} ብር',
      font: 'NotoSansEthiopic',
      bold: true,
      size: 0.07,
      color: '@primary',
      background: '@secondary',
      align: 'center',
    },
    {
      id: 'f',
      type: 'text',
      x: 0.5,
      y: 0.94,
      rotation: 0,
      text: '{{shop_name}} · {{telegram}} · {{phone}}',
      font: 'NotoSansEthiopic',
      bold: false,
      size: 0.03,
      color: '#111111',
      align: 'center',
    },
    { id: 'logo', type: 'logo', x: 0.1, y: 0.07, rotation: 0, width: 0.14, image: { brand: 'logo' } },
  ],
};

describe('resolveTemplate (mirrors the backend)', () => {
  it('fills brand, price, colours, logo and product', () => {
    const out = resolveTemplate(doc, BRAND, { asset_id: 'cut-1' }, '1,500');
    const [product, headline, footer, logo] = out.layers as [ProductLayer, TextLayer, TextLayer, LogoLayer];
    expect(product.image).toEqual({ asset_id: 'cut-1' });
    expect([headline.text, headline.color, headline.background]).toEqual(['1,500 ብር', '#112233', '#F7B801']);
    expect(footer.text).toBe('Abeba Shop · @abebashop · 0911 234 567');
    expect(logo.image).toEqual({ local: 'logo' });
    expect(out.background).toEqual({ type: 'linear', colors: ['#112233', '#FFFFFF'], angle: 90 });
    expect(out.defaults).toBeUndefined();
  });

  it('drops what the seller has not set', () => {
    const out = resolveTemplate(doc, { ...EMPTY_BRAND, phone: '0911 234 567' });
    expect(out.layers.filter((l) => l.type === 'text').map((l) => (l as TextLayer).text)).toEqual([
      '0911 234 567',
    ]);
    expect(out.layers.some((l) => l.type === 'logo')).toBe(false);
    expect((out.layers[0] as ProductLayer).image.placeholder).toBe('product');
  });

  it('falls back to template then app colours', () => {
    const h = resolveTemplate(doc, EMPTY_BRAND, undefined, '9').layers[1] as TextLayer;
    expect([h.color, h.background]).toEqual(['#0E7C5A', '#F7B801']);
  });

  it('fillText tidies separators and keeps a handle that already has @', () => {
    expect(fillText('{{shop_name}} · {{telegram}}', { shop_name: '', telegram: '@x' })).toBe('@x');
    expect(fillText('Call {{phone}}', { phone: '' })).toBe('');
    expect(fillText('No tokens', {})).toBe('No tokens');
    expect(usesPrice(doc)).toBe(true);
  });

  it('withProduct uses the standard placement and keeps the template shadow and stacking', () => {
    const out = withProduct(resolveTemplate(doc, BRAND, undefined, '1'), { local: 'p' }, 0.5, 0.8);
    const p = out.layers[0] as ProductLayer;
    expect(p.image).toEqual({ local: 'p' });
    expect(p.shadow).toBe('soft');
    expect(p.width).toBeCloseTo(Math.min(0.72, (0.62 * 0.5) / 0.8));
    expect(out.layers).toHaveLength(4);
  });
});

describe('template sync', () => {
  const tpl = (slug: string, active = true, revision = 1) => ({
    slug,
    name: { en: slug, am: slug },
    category: 'new',
    document: {},
    suggested_scene: null,
    is_premium: false,
    sort_order: 0,
    revision,
    active,
  });

  it('adds, replaces and removes by slug', () => {
    const cache = { revision: 5, templates: [tpl('a'), tpl('b')] };
    const merged = mergeTemplates(cache, {
      revision: 9,
      templates: [tpl('b', true, 8), tpl('a', false, 9), tpl('c', true, 7)],
    });
    expect(merged.revision).toBe(9);
    expect(merged.templates.map((t) => [t.slug, t.revision])).toEqual([
      ['b', 8],
      ['c', 7],
    ]);
  });
});

describe('batch helpers', () => {
  it('counts AI scene credits per shape, never for the marketplace format', () => {
    expect(sceneCredits(['instagram_portrait', 'telegram', 'story', 'marketplace_white'])).toBe(2);
    expect(sceneCredits(['marketplace_white'])).toBe(0);
    expect(sceneCredits(['instagram_square', 'instagram_portrait', 'story'])).toBe(3);
  });

  it('mapLimit keeps order and never runs more than the limit', async () => {
    let running = 0;
    let peak = 0;
    const out = await mapLimit([1, 2, 3, 4, 5], 2, async (n) => {
      running++;
      peak = Math.max(peak, running);
      await new Promise((r) => setTimeout(r, 5));
      running--;
      return n * 10;
    });
    expect(out).toEqual([10, 20, 30, 40, 50]);
    expect(peak).toBe(2);
  });
});
