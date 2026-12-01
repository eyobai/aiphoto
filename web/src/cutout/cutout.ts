import { api, newIdempotencyKey, unwrap } from '../api/client';
import { ApiError } from '../api/errors';
import { downloadBlob, uploadImage, waitForJob } from '../api/transfer';
import { CutoutMask } from './mask';
import { readPixels, type PreparedPhoto } from './photo';

export type CutoutStage = 'upload' | 'cutout';

/**
 * Server cut-out (BiRefNet): upload the compressed photo, wait for the job, download the result and take only its
 * alpha as the mask. Free for the seller; the photo's own pixels are what end up in the design.
 */
export async function serverCutout(
  photo: PreparedPhoto,
  onProgress: (stage: CutoutStage, fraction: number) => void,
): Promise<CutoutMask> {
  onProgress('upload', 0);
  const assetId = await uploadImage(photo.jpeg, 'original', (f) => onProgress('upload', f));
  onProgress('cutout', 0);
  const job = await unwrap(
    api.POST('/api/v1/cutouts', {
      body: { asset_id: assetId },
      params: { header: { 'idempotency-key': newIdempotencyKey() } },
    }),
  );
  const done = await waitForJob(job, { onUpdate: (j) => onProgress('cutout', j.progress / 100) });
  const url = done.result?.url as string | undefined;
  if (!url) throw ApiError.job('failed');
  const rgba = await readPixels(await downloadBlob(url), photo.width, photo.height);
  const mask = CutoutMask.fromRgba(photo.width, photo.height, rgba);
  if (mask.isEmpty) throw ApiError.job('no_subject');
  return mask;
}
