import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:google_mlkit_subject_segmentation/google_mlkit_subject_segmentation.dart';

import '../../core/api/api_client.dart';
import '../../core/upload/uploader.dart';
import 'mask.dart';
import 'photo.dart';

/// Finds the product in a photo.
abstract class Segmenter {
  String get name;
  Future<CutoutMask> segment(PreparedPhoto photo);
}

class SegmentationUnavailable implements Exception {
  const SegmentationUnavailable(this.reason);
  final String reason;
  @override
  String toString() => 'SegmentationUnavailable($reason)';
}

/// Google ML Kit Subject Segmentation: on the phone, free, offline once the model is downloaded
/// (the manifest asks Play services to fetch it at install). Android only.
class MlKitSegmenter implements Segmenter {
  @override
  String get name => 'mlkit';

  @override
  Future<CutoutMask> segment(PreparedPhoto photo) async {
    if (!Platform.isAndroid) throw const SegmentationUnavailable('ML Kit subject segmentation is Android only');
    final segmenter = SubjectSegmenter(
      options: SubjectSegmenterOptions(
        enableForegroundConfidenceMask: true,
        enableForegroundBitmap: false,
        enableMultipleSubjects: SubjectResultOptions(enableConfidenceMask: false, enableSubjectBitmap: false),
      ),
    );
    try {
      final result = await segmenter.processImage(InputImage.fromFilePath(photo.file.path));
      final conf = result.foregroundConfidenceMask;
      if (conf == null || conf.length != photo.width * photo.height) {
        throw SegmentationUnavailable('unexpected mask size ${conf?.length}');
      }
      final mask = CutoutMask.fromConfidence(photo.width, photo.height, conf);
      if (mask.isEmpty) throw const SegmentationUnavailable('no subject found');
      return mask;
    } on SegmentationUnavailable {
      rethrow;
    } catch (e) {
      // Typically: model still downloading, or Play services missing/outdated.
      throw SegmentationUnavailable('$e');
    } finally {
      await segmenter.close();
    }
  }
}

/// Server fallback: upload the (compressed) photo, BiRefNet cuts it out, download the result.
class ServerSegmenter implements Segmenter {
  ServerSegmenter(this.api);

  final ApiClient api;

  @override
  String get name => 'server';

  @override
  Future<CutoutMask> segment(PreparedPhoto photo, {void Function(double)? onUploadProgress}) async {
    final asset = await Uploader(api).upload(
      photo.jpeg,
      kind: 'original',
      contentType: 'image/jpeg',
      onProgress: onUploadProgress,
    );
    final job = await JobPoller(api).wait(
      await api.createCutout(assetId: asset.assetId, idempotencyKey: 'cutout-${asset.assetId}'),
    );
    final png = await api.download(job.resultUrl!);
    final img = await decodeImage(png);
    final data = await img.toByteData(format: ui.ImageByteFormat.rawRgba);
    final rgba = data!.buffer.asUint8List();
    final mask = img.width == photo.width && img.height == photo.height
        ? CutoutMask.fromRgba(img.width, img.height, rgba)
        : _resizeMask(CutoutMask.fromRgba(img.width, img.height, rgba), photo.width, photo.height);
    img.dispose();
    return mask;
  }
}

/// Nearest-neighbour resize (the server keeps the input size, so this is a safety net).
CutoutMask _resizeMask(CutoutMask m, int w, int h) {
  final out = Uint8List(w * h);
  for (var y = 0; y < h; y++) {
    final sy = (y * m.height / h).floor();
    for (var x = 0; x < w; x++) {
      out[y * w + x] = m.alpha[sy * m.width + (x * m.width / w).floor()];
    }
  }
  return CutoutMask(w, h, out);
}

/// Tries each segmenter in order: the phone first (free, no upload), the server if that fails.
class CutoutService {
  CutoutService(this.segmenters);

  final List<Segmenter> segmenters;

  Future<(CutoutMask, String)> cutout(PreparedPhoto photo) async {
    Object? lastError;
    for (final s in segmenters) {
      try {
        return (await s.segment(photo), s.name);
      } catch (e) {
        lastError = e;
      }
    }
    throw lastError ?? const SegmentationUnavailable('no segmenter');
  }
}
