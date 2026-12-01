class Me {
  const Me({required this.userId, required this.plan, required this.hasPro, required this.credits});

  final String userId;
  final String plan;
  final bool hasPro;
  final int credits;

  factory Me.fromJson(Map<String, Object?> j) => Me(
    userId: j['user_id']! as String,
    plan: j['plan']! as String,
    hasPro: j['has_pro']! as bool,
    credits: (j['credits']! as num).toInt(),
  );
}

class UploadTicket {
  const UploadTicket({required this.assetId, required this.uploadUrl, required this.headers});

  final String assetId;
  final String uploadUrl;
  final Map<String, String> headers;

  factory UploadTicket.fromJson(Map<String, Object?> j) => UploadTicket(
    assetId: j['asset_id']! as String,
    uploadUrl: j['upload_url']! as String,
    headers: (j['headers']! as Map).cast<String, String>(),
  );
}

class AssetInfo {
  const AssetInfo({required this.assetId, required this.status, this.url, this.width, this.height});

  final String assetId;
  final String status;
  final String? url;
  final int? width;
  final int? height;

  factory AssetInfo.fromJson(Map<String, Object?> j) => AssetInfo(
    assetId: j['asset_id']! as String,
    status: j['status']! as String,
    url: j['url'] as String?,
    width: (j['width'] as num?)?.toInt(),
    height: (j['height'] as num?)?.toInt(),
  );
}

enum JobStatus { queued, running, succeeded, failed }

class Job {
  const Job({required this.id, required this.status, required this.progress, this.error, this.result});

  final String id;
  final JobStatus status;
  final int progress;
  final String? error;
  final Map<String, Object?>? result;

  bool get done => status == JobStatus.succeeded || status == JobStatus.failed;
  String? get resultUrl => result?['url'] as String?;
  String? get resultAssetId => result?['asset_id'] as String?;

  factory Job.fromJson(Map<String, Object?> j) => Job(
    id: j['job_id']! as String,
    status: JobStatus.values.byName(j['status']! as String),
    progress: (j['progress']! as num).toInt(),
    error: j['error'] as String?,
    result: (j['result'] as Map?)?.cast<String, Object?>(),
  );
}

class ScenePreset {
  const ScenePreset({required this.slug, required this.nameEn, required this.nameAm});

  final String slug;
  final String nameEn;
  final String nameAm;

  String name(String languageCode) => languageCode == 'am' ? nameAm : nameEn;

  factory ScenePreset.fromJson(Map<String, Object?> j) {
    final name = (j['name']! as Map).cast<String, String>();
    return ScenePreset(slug: j['slug']! as String, nameEn: name['en'] ?? '', nameAm: name['am'] ?? '');
  }
}

/// Errors the UI can explain to the seller.
sealed class ApiFailure implements Exception {
  const ApiFailure();
}

class Offline extends ApiFailure {
  const Offline();
}

class NotEnoughCredits extends ApiFailure {
  const NotEnoughCredits(this.balance, this.required);
  final int balance;
  final int required;
}

class RateLimited extends ApiFailure {
  const RateLimited();
}

class JobFailed extends ApiFailure {
  const JobFailed(this.code);

  /// Stable codes from the backend: content_rejected, all_providers_failed, rate_limited, ...
  final String code;
}

class ServerError extends ApiFailure {
  const ServerError(this.statusCode, [this.message]);
  final int? statusCode;
  final String? message;

  @override
  String toString() => 'ServerError($statusCode, $message)';
}
