import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { hasBrand, loadLogo, toBrand, useBrandKit } from '../api/brand';
import { errorMessage } from '../api/errors';
import { Shell } from '../components/Shell';
import { serverCutout, type CutoutStage } from '../cutout/cutout';
import { MaskHistory, type CutoutMask, type Point } from '../cutout/mask';
import { preparePhoto } from '../cutout/photo';
import { cx } from '../lib/cx';
import { t } from '../i18n/i18n';
import { session, useSession } from '../state/session';

type Status =
  | { kind: 'working'; stage: 'prepare' | CutoutStage; fraction: number }
  | { kind: 'error'; error: unknown }
  | { kind: 'ready' };

export function CutoutPage() {
  const { file, mask } = useSession();
  const [status, setStatus] = useState<Status>({ kind: 'working', stage: 'prepare', fraction: 0 });
  const started = useRef<File | null>(null);

  const run = useCallback(async (f: File) => {
    setStatus({ kind: 'working', stage: 'prepare', fraction: 0 });
    try {
      const photo = await preparePhoto(f);
      const m = await serverCutout(photo, (stage, fraction) =>
        setStatus({ kind: 'working', stage, fraction }),
      );
      session.setCutout(photo, m);
      setStatus({ kind: 'ready' });
    } catch (error) {
      setStatus({ kind: 'error', error });
    }
  }, []);

  useEffect(() => {
    if (file && started.current !== file) {
      started.current = file;
      void run(file);
    }
  }, [file, run]);

  if (!file) return <Navigate to="/" replace />;

  if (status.kind === 'error') {
    return (
      <Shell>
        <div className="flex flex-1 flex-col items-center justify-center gap-4 text-center" role="alert">
          <p className="text-lg font-medium">{t('We could not cut out the product.')}</p>
          <p className="text-black/60">{errorMessage(status.error)}</p>
          <button
            type="button"
            className="rounded-xl bg-brand-500 px-6 py-3 text-white"
            onClick={() => run(file)}
          >
            {t('Try again')}
          </button>
        </div>
      </Shell>
    );
  }

  if (status.kind === 'working' || !mask) {
    const label =
      status.kind === 'working' && status.stage === 'upload'
        ? t('Sending photo… {percent}%', { percent: Math.round(status.fraction * 100) })
        : status.kind === 'working' && status.stage === 'cutout'
          ? t('Cutting out your product…')
          : t('Preparing photo…');
    return (
      <Shell>
        <div className="flex flex-1 flex-col items-center justify-center gap-4" aria-live="polite">
          <div className="size-12 animate-spin rounded-full border-4 border-brand-200 border-t-brand-500" />
          <p>{label}</p>
        </div>
      </Shell>
    );
  }

  return <TouchUp />;
}

function TouchUp() {
  const navigate = useNavigate();
  const { photo, mask } = useSession();
  const preview = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<HTMLCanvasElement>(null);
  const history = useRef(new MaskHistory());
  const stroke = useRef<Point[]>([]);
  const [restore, setRestore] = useState(false);
  const [brush, setBrush] = useState(0.025); // fraction of the photo's long side
  const [canUndo, setCanUndo] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const brand = useBrandKit();

  const draw = useCallback(
    (m: CutoutMask) => {
      const canvas = preview.current;
      if (!canvas || !photo) return;
      canvas.width = photo.width;
      canvas.height = photo.height;
      const rgba = new Uint8ClampedArray(photo.rgba);
      for (let i = 0; i < m.alpha.length; i++) rgba[i * 4 + 3] = m.alpha[i];
      canvas.getContext('2d')!.putImageData(new ImageData(rgba, photo.width, photo.height), 0, 0);
    },
    [photo],
  );

  useEffect(() => {
    if (mask) draw(mask);
  }, [mask, draw]);

  if (!photo || !mask) return null;
  const radius = brush * Math.max(photo.width, photo.height);

  const toImage = (e: React.PointerEvent<HTMLCanvasElement>): Point => {
    const r = e.currentTarget.getBoundingClientRect();
    return {
      x: ((e.clientX - r.left) / r.width) * photo.width,
      y: ((e.clientY - r.top) / r.height) * photo.height,
    };
  };

  const paintOverlay = () => {
    const c = overlay.current!;
    c.width = photo.width;
    c.height = photo.height;
    const ctx = c.getContext('2d')!;
    const pts = stroke.current;
    if (!pts.length) return;
    ctx.strokeStyle = restore ? 'rgba(46,125,50,0.5)' : 'rgba(211,47,47,0.5)';
    ctx.lineWidth = radius * 2;
    ctx.lineCap = ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (const p of pts) ctx.lineTo(p.x, p.y);
    if (pts.length === 1) ctx.lineTo(pts[0].x + 0.1, pts[0].y);
    ctx.stroke();
  };

  const end = () => {
    if (!stroke.current.length) return;
    history.current.push(mask);
    setCanUndo(true);
    const edited = mask.copy();
    edited.stroke(stroke.current, radius, restore);
    stroke.current = [];
    paintOverlay();
    session.setMask(edited);
  };

  const undo = () => {
    const prev = history.current.pop();
    if (prev) session.setMask(prev);
    setCanUndo(history.current.canUndo);
  };

  const next = async () => {
    setLeaving(true);
    // The brand kit fills templates and the auto-applied footer; without it (offline) the design still works.
    const kit = brand.data;
    const logo = await loadLogo(kit).catch(() => null);
    const ctx = kit ? { brand: toBrand(kit), autoApply: kit.auto_apply && hasBrand(kit), logo } : null;
    if (session.commitCutout(ctx)) navigate('/editor');
    else setLeaving(false);
  };

  return (
    <Shell
      actions={
        <button
          type="button"
          className="rounded-full bg-brand-500 px-4 py-1.5 text-sm font-medium text-white"
          onClick={() => void next()}
          disabled={leaving}
        >
          {t('Next')}
        </button>
      }
    >
      <h1 className="mb-1 text-lg font-semibold">{t('Fix the edges')}</h1>
      <p className="mb-3 text-sm text-black/60">
        {t('Paint over background to erase it, or over missing parts to restore them.')}
      </p>
      <div
        className="checkerboard relative mx-auto w-full overflow-hidden rounded-xl"
        style={{ aspectRatio: `${photo.width} / ${photo.height}`, maxHeight: '60vh' }}
      >
        <canvas ref={preview} className="absolute inset-0 size-full" aria-label={t('Cut-out preview')} />
        <canvas
          ref={overlay}
          className="absolute inset-0 size-full touch-none"
          data-testid="brush"
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            stroke.current = [toImage(e)];
            paintOverlay();
          }}
          onPointerMove={(e) => {
            if (!stroke.current.length) return;
            stroke.current.push(toImage(e));
            paintOverlay();
          }}
          onPointerUp={end}
          onPointerCancel={end}
        />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <div className="flex overflow-hidden rounded-xl border border-black/15" role="group">
          {[false, true].map((r) => (
            <button
              key={String(r)}
              type="button"
              aria-pressed={restore === r}
              className={cx('px-4 py-2', restore === r ? 'bg-ink text-white' : 'bg-white')}
              onClick={() => setRestore(r)}
            >
              {r ? t('Restore') : t('Erase')}
            </button>
          ))}
        </div>
        <label className="flex flex-1 items-center gap-2 text-sm">
          {t('Brush')}
          <input
            type="range"
            min={0.008}
            max={0.08}
            step={0.002}
            value={brush}
            onChange={(e) => setBrush(Number(e.target.value))}
            className="flex-1 accent-brand-500"
          />
        </label>
        <button
          type="button"
          className="rounded-xl border border-black/15 bg-white px-4 py-2 disabled:opacity-40"
          disabled={!canUndo}
          onClick={undo}
        >
          {t('Undo')}
        </button>
      </div>
    </Shell>
  );
}
