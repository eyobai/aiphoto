import { useEffect, useRef, useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { Shell } from '../components/Shell';
import { BackgroundPanel } from '../components/BackgroundPanel';
import { TextPanel } from '../components/TextPanel';
import { aspectValue, clamp, productOf, scaleLayer, type Layer, type ShadowMode } from '../editor/document';
import { geometryOf, hitTest, loadDocumentFonts, paintDocument } from '../editor/renderer';
import { cx } from '../lib/cx';
import { t } from '../i18n/i18n';
import { session, useSession } from '../state/session';

type Panel = 'background' | 'text' | null;

export function EditorPage() {
  const s = useSession();
  const [panel, setPanel] = useState<Panel>(null);
  const logoInput = useRef<HTMLInputElement>(null);
  const selected = s.doc.layers.find((l) => l.id === s.selectedId) ?? null;

  if (!productOf(s.doc)) return <Navigate to="/" replace />;

  const addLogo = async (file: File | undefined) => {
    if (!file) return;
    session.addLogo(await createImageBitmap(file, { resizeWidth: 600, resizeQuality: 'high' }));
  };

  return (
    <Shell
      actions={
        <Link
          to="/export"
          className="rounded-full bg-brand-500 px-4 py-1.5 text-sm font-medium text-white"
          onClick={() => session.select(null)}
        >
          {t('Save')}
        </Link>
      }
    >
      <div className="mb-3 flex justify-center gap-1" role="group" aria-label={t('Shape')}>
        {['1:1', '4:5', '9:16'].map((a) => (
          <button
            key={a}
            type="button"
            aria-pressed={s.doc.aspect === a}
            className={cx(
              'rounded-lg px-4 py-1.5 text-sm',
              s.doc.aspect === a ? 'bg-ink text-white' : 'bg-white',
            )}
            onClick={() => session.setAspect(a)}
          >
            {a}
          </button>
        ))}
      </div>

      <EditorCanvas />
      <p className="mt-2 text-center text-xs text-black/50">
        {t('Tap to select. Drag to move, pinch to resize, twist to rotate.')}
      </p>

      {selected?.type === 'product' && (
        <ShadowPicker
          value={selected.shadow}
          onChange={(shadow) => session.updateLayer({ ...selected, shadow })}
        />
      )}

      <nav className="mt-3 grid grid-cols-4 gap-2" aria-label={t('Tools')}>
        <Tool
          label={t('Background')}
          icon="🖼️"
          active={panel === 'background'}
          onClick={() => setPanel(panel === 'background' ? null : 'background')}
        />
        <Tool
          label={t('Text')}
          icon="Aa"
          active={panel === 'text'}
          onClick={() => {
            if (selected?.type !== 'text') session.addText(t('New stock'));
            setPanel('text');
          }}
        />
        <Tool label={t('Logo')} icon="🏷️" onClick={() => logoInput.current?.click()} />
        <Tool
          label={t('Delete')}
          icon="🗑️"
          disabled={!selected || selected.type === 'product'}
          onClick={() => session.removeSelected()}
        />
      </nav>
      <input
        ref={logoInput}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        hidden
        onChange={(e) => void addLogo(e.target.files?.[0])}
      />

      {panel === 'background' && <BackgroundPanel onClose={() => setPanel(null)} />}
      {panel === 'text' && selected?.type === 'text' && (
        <TextPanel layer={selected} onClose={() => setPanel(null)} />
      )}
    </Shell>
  );
}

function Tool({
  label,
  icon,
  onClick,
  active,
  disabled,
}: {
  label: string;
  icon: string;
  onClick: () => void;
  active?: boolean;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={cx(
        'flex flex-col items-center gap-1 rounded-xl py-2 text-sm disabled:opacity-35',
        active ? 'bg-ink text-white' : 'bg-white',
      )}
    >
      <span aria-hidden className="text-lg leading-none">
        {icon}
      </span>
      {label}
    </button>
  );
}

function ShadowPicker({ value, onChange }: { value: ShadowMode; onChange: (v: ShadowMode) => void }) {
  const options: [ShadowMode, string][] = [
    ['none', t('No shadow')],
    ['contact', t('On surface')],
    ['soft', t('Soft')],
  ];
  return (
    <div
      className="mt-3 flex items-center justify-center gap-1 text-sm"
      role="group"
      aria-label={t('Shadow')}
    >
      {options.map(([v, label]) => (
        <button
          key={v}
          type="button"
          aria-pressed={value === v}
          className={cx('rounded-lg px-3 py-1.5', value === v ? 'bg-ink text-white' : 'bg-white')}
          onClick={() => onChange(v)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

interface Gesture {
  layer: Layer;
  pointers: Map<number, { x: number; y: number }>;
  start: Map<number, { x: number; y: number }>;
}

/** Interactive canvas: tap to select, one finger drags, two fingers pinch (resize) and twist (rotate). */
function EditorCanvas() {
  const s = useSession();
  const canvas = useRef<HTMLCanvasElement>(null);
  const gesture = useRef<Gesture | null>(null);
  const [fontsReady, setFontsReady] = useState(0);
  const aspect = aspectValue(s.doc.aspect);

  useEffect(() => {
    void loadDocumentFonts(s.doc).then(() => setFontsReady((n) => n + 1));
  }, [s.doc]);

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const W = Math.round(c.clientWidth * dpr);
    const H = Math.round(W / aspect);
    if (c.width !== W || c.height !== H) {
      c.width = W;
      c.height = H;
    }
    const ctx = c.getContext('2d')!;
    ctx.clearRect(0, 0, W, H);
    paintDocument(ctx, s.doc, W, H, s.images, { selectedId: s.selectedId });
  }, [s.doc, s.images, s.selectedId, aspect, fontsReady]);

  const local = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const c = e.currentTarget;
    const r = c.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * c.width, y: ((e.clientY - r.top) / r.height) * c.height };
  };

  const hit = (p: { x: number; y: number }): Layer | null => {
    const c = canvas.current!;
    const ctx = c.getContext('2d')!;
    const { doc, images } = session.get();
    for (const layer of [...doc.layers].reverse()) {
      const g = geometryOf(ctx, layer, c.width, c.height, images);
      if (g && hitTest(g, p.x, p.y, c.width * 0.02)) return layer;
    }
    return null;
  };

  const onDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = local(e);
    const g = gesture.current;
    if (g) {
      // Second finger: restart from the layer as it is now, with both pointers.
      g.pointers.set(e.pointerId, p);
      g.layer = session.get().doc.layers.find((l) => l.id === g.layer.id) ?? g.layer;
      g.start = new Map(g.pointers);
      return;
    }
    const layer = hit(p);
    session.select(layer?.id ?? null);
    if (layer)
      gesture.current = { layer, pointers: new Map([[e.pointerId, p]]), start: new Map([[e.pointerId, p]]) };
  };

  const onMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const g = gesture.current;
    if (!g || !g.pointers.has(e.pointerId)) return;
    g.pointers.set(e.pointerId, local(e));
    const c = canvas.current!;
    const ids = [...g.start.keys()].filter((id) => g.pointers.has(id));
    const now = ids.map((id) => g.pointers.get(id)!);
    const was = ids.map((id) => g.start.get(id)!);
    const centre = (ps: { x: number; y: number }[]) => ({
      x: ps.reduce((a, p) => a + p.x, 0) / ps.length,
      y: ps.reduce((a, p) => a + p.y, 0) / ps.length,
    });
    const c0 = centre(was);
    const c1 = centre(now);
    let layer: Layer = {
      ...g.layer,
      x: clamp(g.layer.x + (c1.x - c0.x) / c.width, -0.2, 1.2),
      y: clamp(g.layer.y + (c1.y - c0.y) / c.height, -0.2, 1.2),
    };
    if (now.length >= 2) {
      const d0 = Math.hypot(was[1].x - was[0].x, was[1].y - was[0].y);
      const d1 = Math.hypot(now[1].x - now[0].x, now[1].y - now[0].y);
      const a0 = Math.atan2(was[1].y - was[0].y, was[1].x - was[0].x);
      const a1 = Math.atan2(now[1].y - now[0].y, now[1].x - now[0].x);
      if (d0 > 0) layer = scaleLayer(layer, d1 / d0);
      layer = { ...layer, rotation: g.layer.rotation + (a1 - a0) };
    }
    session.updateLayer(layer);
  };

  const onUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const g = gesture.current;
    if (!g) return;
    g.pointers.delete(e.pointerId);
    if (g.pointers.size === 0) {
      gesture.current = null;
    } else {
      // One finger left: continue as a drag from here.
      g.layer = session.get().doc.layers.find((l) => l.id === g.layer.id) ?? g.layer;
      g.start = new Map(g.pointers);
    }
  };

  /** Desktop: mouse wheel resizes the selected layer. */
  const onWheel = (e: React.WheelEvent) => {
    const sel = session.get().doc.layers.find((l) => l.id === session.get().selectedId);
    if (sel) session.updateLayer(scaleLayer(sel, e.deltaY < 0 ? 1.05 : 1 / 1.05));
  };

  return (
    <canvas
      ref={canvas}
      className="mx-auto w-full touch-none rounded-xl bg-white shadow-sm"
      style={{ aspectRatio: `${aspect}`, maxHeight: '58vh', maxWidth: `calc(58vh * ${aspect})` }}
      aria-label={t('Design canvas')}
      data-testid="editor-canvas"
      onPointerDown={onDown}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerCancel={onUp}
      onWheel={onWheel}
    />
  );
}
