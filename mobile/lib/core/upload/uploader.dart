import 'dart:typed_data';

import '../api/api_client.dart';
import '../api/models.dart';

/// Uploads one file in three retryable steps: ticket -> PUT to storage -> complete.
///
/// Each step can be repeated. If the PUT keeps failing because the presigned URL expired (the
/// phone was offline for a while), a fresh URL is requested for the same asset.
class Uploader {
  Uploader(this.api);

  final ApiClient api;

  Future<AssetInfo> upload(
    Uint8List bytes, {
    required String kind,
    required String contentType,
    void Function(double progress)? onProgress,
  }) async {
    var ticket = await api.createUpload(kind: kind, contentType: contentType, sizeBytes: bytes.length);
    for (var attempt = 0; ; attempt++) {
      try {
        await api.putBytes(ticket, bytes, onProgress: onProgress);
        break;
      } on ServerError catch (e) {
        // 403 from storage = signature expired; get a new URL once.
        if (e.statusCode == 403 && attempt == 0) {
          ticket = await api.renewUploadUrl(ticket.assetId);
          continue;
        }
        rethrow;
      }
    }
    return api.completeUpload(ticket.assetId);
  }
}

/// Polls a job until it finishes. Starts fast (jobs often take a few seconds) then slows down.
class JobPoller {
  JobPoller(this.api, {this.timeout = const Duration(minutes: 3)});

  final ApiClient api;
  final Duration timeout;

  Future<Job> wait(Job job, {void Function(Job)? onUpdate}) async {
    final deadline = DateTime.now().add(timeout);
    var current = job;
    var delay = const Duration(milliseconds: 800);
    while (!current.done) {
      if (DateTime.now().isAfter(deadline)) throw const JobFailed('timeout');
      await Future<void>.delayed(delay);
      try {
        current = await api.job(current.id);
        onUpdate?.call(current);
      } on Offline {
        // Keep polling through short outages; the deadline still applies.
      }
      delay = Duration(milliseconds: (delay.inMilliseconds * 1.5).clamp(800, 4000).round());
    }
    if (current.status == JobStatus.failed) throw JobFailed(current.error ?? 'failed');
    return current;
  }
}
