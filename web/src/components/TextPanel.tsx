import type { TextLayer } from '../editor/document';
import { TEXT_COLORS } from '../editor/palette';
import { EDITOR_FONTS, FONT_FALLBACK } from '../editor/renderer';
import { cx } from '../lib/cx';
import { t } from '../i18n/i18n';
import { session } from '../state/session';

/** Quick starts sellers use every day. */
const QUICK = ['አዲስ ዕቃ ገብቷል', 'ቅናሽ!', 'ዋጋ፦ 1,500 ብር', 'ለማዘዝ በቴሌግራም ይላኩ'];

export function TextPanel({ layer, onClose }: { layer: TextLayer; onClose: () => void }) {
  const update = (change: Partial<TextLayer>) => session.updateLayer({ ...layer, ...change });
  return (
    <section className="mt-3 flex flex-col gap-3 rounded-2xl bg-white p-3 shadow-sm" aria-label={t('Text')}>
      <div className="flex items-start gap-2">
        <textarea
          value={layer.text}
          rows={2}
          maxLength={200}
          autoFocus
          aria-label={t('Text')}
          onChange={(e) => update({ text: e.target.value })}
          className="flex-1 rounded-xl border border-black/15 p-3 text-lg"
          style={{ fontFamily: `"${layer.font}", ${FONT_FALLBACK}` }}
        />
        <button
          type="button"
          className="px-2 text-xl leading-none text-black/50"
          aria-label={t('Close')}
          onClick={onClose}
        >
          ×
        </button>
      </div>
      <div className="flex flex-wrap gap-2">
        {QUICK.map((q) => (
          <button
            key={q}
            type="button"
            className="rounded-full bg-cream px-3 py-1 text-sm"
            onClick={() => update({ text: q })}
          >
            {q}
          </button>
        ))}
      </div>
      <div className="flex gap-2 overflow-x-auto pb-1">
        {EDITOR_FONTS.map((f) => (
          <button
            key={f.family}
            type="button"
            aria-pressed={layer.font === f.family}
            title={f.label}
            className={cx(
              'shrink-0 rounded-lg border px-3 py-1.5',
              layer.font === f.family ? 'border-ink bg-ink text-white' : 'border-black/15',
            )}
            style={{ fontFamily: `"${f.family}", ${FONT_FALLBACK}` }}
            onClick={() => update({ font: f.family })}
          >
            አበበ Abc
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={layer.bold}
            onChange={(e) => update({ bold: e.target.checked })}
            className="accent-brand-500"
          />
          {t('Bold')}
        </label>
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={!!layer.background}
            onChange={(e) =>
              update(
                e.target.checked ? { background: '#D62828', color: '#FFFFFF' } : { background: undefined },
              )
            }
            className="accent-brand-500"
          />
          {t('Label')}
        </label>
        <label className="flex flex-1 items-center gap-2">
          {t('Size')}
          <input
            type="range"
            min={0.03}
            max={0.2}
            step={0.005}
            value={layer.size}
            onChange={(e) => update({ size: Number(e.target.value) })}
            className="flex-1 accent-brand-500"
          />
        </label>
      </div>
      <ColorRow label={t('Colour')} value={layer.color} onPick={(color) => update({ color })} />
      {layer.background && (
        <ColorRow
          label={t('Label colour')}
          value={layer.background}
          onPick={(background) => update({ background })}
        />
      )}
    </section>
  );
}

function ColorRow({ label, value, onPick }: { label: string; value: string; onPick: (c: string) => void }) {
  return (
    <div className="flex items-center gap-2" role="group" aria-label={label}>
      <span className="w-20 text-sm">{label}</span>
      {TEXT_COLORS.map((c) => (
        <button
          key={c}
          type="button"
          aria-label={c}
          aria-pressed={value.toUpperCase() === c}
          className={cx(
            'size-7 rounded-full border',
            value.toUpperCase() === c ? 'ring-2 ring-brand-500 ring-offset-2' : 'border-black/15',
          )}
          style={{ background: c }}
          onClick={() => onPick(c)}
        />
      ))}
    </div>
  );
}
