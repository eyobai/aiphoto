import 'dart:async';
import 'dart:io' show Platform;
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:uuid/uuid.dart';

import '../storage/token_store.dart';
import 'models.dart';
import 'retry.dart';

/// Typed access to the backend. All failures surface as [ApiFailure].
class ApiClient {
  ApiClient({required String baseUrl, required TokenStore tokens, Dio? dio, Dio? storageDio})
    : _tokens = tokens, // ignore: prefer_initializing_formals (public name differs from the private field)
      _dio = dio ?? Dio(),
      _storage = storageDio ?? Dio() {
    _dio.options
      ..baseUrl = '$baseUrl/api/v1'
      ..connectTimeout = const Duration(seconds: 15)
      ..sendTimeout = const Duration(seconds: 60)
      ..receiveTimeout = const Duration(seconds: 30);
    _dio.interceptors.addAll([
      InterceptorsWrapper(onRequest: _authorize),
      RetryInterceptor(_dio),
    ]);
    // Presigned S3 URLs: no auth header (the signature is in the URL).
    _storage.options
      ..connectTimeout = const Duration(seconds: 15)
      ..sendTimeout = const Duration(seconds: 120)
      ..receiveTimeout = const Duration(seconds: 60);
    _storage.interceptors.add(RetryInterceptor(_storage));
  }

  final TokenStore _tokens;
  final Dio _dio;
  final Dio _storage;
  static const _uuid = Uuid();
  Completer<String>? _registering;

  static String newIdempotencyKey() => _uuid.v4();

  // ---------------------------------------------------------------------------------- auth

  Future<void> _authorize(RequestOptions o, RequestInterceptorHandler h) async {
    if (o.path == '/devices' || o.path.startsWith('/scene-presets')) return h.next(o);
    try {
      o.headers['Authorization'] = 'Bearer ${await _token()}';
      h.next(o);
    } on DioException catch (e) {
      h.reject(e);
    } catch (e) {
      h.reject(DioException(requestOptions: o, error: e));
    }
  }

  /// The device token, registering this install on first use (only once, even if several
  /// requests start at the same time).
  Future<String> _token() async {
    final existing = await _tokens.read();
    if (existing != null) return existing;
    if (_registering != null) return _registering!.future;
    final c = _registering = Completer<String>();
    try {
      final r = await _dio.post<Map<String, Object?>>(
        '/devices',
        data: {'platform': Platform.isIOS ? 'ios' : 'android', 'locale': 'am'},
        options: Options(headers: {'Idempotency-Key': newIdempotencyKey()}),
      );
      final token = r.data!['token']! as String;
      await _tokens.write(token);
      c.complete(token);
      return token;
    } catch (e) {
      c.completeError(e);
      rethrow;
    } finally {
      _registering = null;
    }
  }

  // ------------------------------------------------------------------------------- calls

  Future<Me> me() => _call(() async => Me.fromJson((await _dio.get<Map<String, Object?>>('/me')).data!));

  Future<List<ScenePreset>> scenePresets() => _call(() async {
    final r = await _dio.get<List<Object?>>('/scene-presets');
    return r.data!.map((e) => ScenePreset.fromJson((e! as Map).cast<String, Object?>())).toList();
  });

  Future<UploadTicket> createUpload({required String kind, required String contentType, required int sizeBytes}) =>
      _call(() async {
        final r = await _dio.post<Map<String, Object?>>(
          '/uploads',
          data: {'kind': kind, 'content_type': contentType, 'size_bytes': sizeBytes},
        );
        return UploadTicket.fromJson(r.data!);
      });

  Future<UploadTicket> renewUploadUrl(String assetId) => _call(
    () async => UploadTicket.fromJson((await _dio.post<Map<String, Object?>>('/uploads/$assetId/url')).data!),
  );

  Future<void> putBytes(UploadTicket t, Uint8List bytes, {void Function(double)? onProgress}) => _call(() async {
    await _storage.put<void>(
      t.uploadUrl,
      data: bytes, // raw bytes, not a stream, so a retry can send them again
      options: Options(headers: {...t.headers, Headers.contentLengthHeader: bytes.length}),
      onSendProgress: onProgress == null ? null : (sent, total) => onProgress(total > 0 ? sent / total : 0),
    );
  });

  Future<AssetInfo> completeUpload(String assetId) => _call(
    () async => AssetInfo.fromJson(
      (await _dio.post<Map<String, Object?>>(
        '/uploads/$assetId/complete',
        options: Options(headers: {'Idempotency-Key': assetId}), // completing twice is harmless
      )).data!,
    ),
  );

  Future<Job> createScene({
    String? preset,
    String? prompt,
    required String aspectRatio,
    required int seed,
    required String idempotencyKey,
  }) => _call(() async {
    final r = await _dio.post<Map<String, Object?>>(
      '/scenes',
      data: {
        'preset': ?preset,
        if (prompt != null && prompt.trim().isNotEmpty) 'prompt': prompt.trim(),
        'aspect_ratio': aspectRatio,
        'seed': seed,
      },
      options: Options(headers: {'Idempotency-Key': idempotencyKey}),
    );
    return Job.fromJson(r.data!);
  });

  Future<Job> createCutout({required String assetId, required String idempotencyKey}) => _call(() async {
    final r = await _dio.post<Map<String, Object?>>(
      '/cutouts',
      data: {'asset_id': assetId},
      options: Options(headers: {'Idempotency-Key': idempotencyKey}),
    );
    return Job.fromJson(r.data!);
  });

  Future<Job> job(String id) =>
      _call(() async => Job.fromJson((await _dio.get<Map<String, Object?>>('/jobs/$id')).data!));

  Future<Uint8List> download(String url) => _call(() async {
    final r = await _storage.get<List<int>>(url, options: Options(responseType: ResponseType.bytes));
    return Uint8List.fromList(r.data!);
  });

  // ------------------------------------------------------------------------------ errors

  Future<T> _call<T>(Future<T> Function() fn) async {
    try {
      return await fn();
    } on DioException catch (e) {
      throw mapError(e);
    }
  }

  static ApiFailure mapError(DioException e) {
    if (e.error is ApiFailure) return e.error! as ApiFailure;
    if (RetryInterceptor.isRetryable(e) && e.response == null) return const Offline();
    final status = e.response?.statusCode;
    final data = e.response?.data;
    final detail = data is Map ? data['detail'] : null;
    if (status == 402 && detail is Map) {
      return NotEnoughCredits((detail['balance'] as num?)?.toInt() ?? 0, (detail['required'] as num?)?.toInt() ?? 1);
    }
    if (status == 429) return const RateLimited();
    return ServerError(status, detail?.toString());
  }
}
