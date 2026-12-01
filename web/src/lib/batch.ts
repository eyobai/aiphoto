import type { components } from '../api/schema';
import { EXPORT_PRESETS } from '../editor/presets';

export const MAX_PHOTOS = 20;
export type Preset = components['schemas']['BatchIn']['presets'][number];

/** AI scenes are generated once per output shape (the marketplace format is always white): what a batch costs. */
export function sceneCredits(presets: readonly string[]): number {
  const shapes = new Set(
    EXPORT_PRESETS.filter((p) => presets.includes(p.slug) && p.slug !== 'marketplace_white').map((p) =>
      (p.width / p.height).toFixed(3),
    ),
  );
  return shapes.size;
}
