import { session } from '../state/session';
import { documentForPreset, type ExportPreset } from './presets';
import { canvasToJpeg, renderToCanvas } from './renderer';

/** Renders one export in the browser: the same painter as the editor, at the preset's exact size. */
export async function renderExport(preset: ExportPreset, watermark: string | undefined): Promise<File> {
  const { doc, images, productAspect } = session.get();
  const canvas = await renderToCanvas(
    documentForPreset(doc, preset, productAspect),
    images,
    preset.width,
    preset.height,
    { watermark },
  );
  const blob = await canvasToJpeg(canvas, 0.9);
  canvas.width = canvas.height = 0;
  return new File([blob], `aiphoto-${preset.slug}-${Date.now()}.jpg`, { type: 'image/jpeg' });
}
