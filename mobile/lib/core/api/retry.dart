import 'dart:async';
import 'dart:math' as math;

import 'package:dio/dio.dart';

/// Retries requests that are safe to repeat when the connection drops or the server hiccups.
///
/// Safe = GET/HEAD/PUT (the S3 upload is a PUT of the same bytes), or any request carrying an
/// `Idempotency-Key` header (the backend returns the same job for the same key). Uses exponential
/// backoff with jitter: 1s, 2s, 4s, 8s (+/- 30%).
class RetryInterceptor extends Interceptor {
  RetryInterceptor(this.dio, {this.maxRetries = 4, this.baseDelay = const Duration(seconds: 1), math.Random? random})
    : _random = random ?? math.Random();

  final Dio dio;
  final int maxRetries;
  final Duration baseDelay;
  final math.Random _random;

  static const _attemptKey = 'retry_attempt';

  static bool isRetryable(DioException e) {
    switch (e.type) {
      case DioExceptionType.connectionError:
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
        return true;
      case DioExceptionType.badResponse:
        final code = e.response?.statusCode ?? 0;
        return code == 408 || code == 502 || code == 503 || code == 504;
      default:
        return false;
    }
  }

  static bool isSafeToRepeat(RequestOptions o) {
    final m = o.method.toUpperCase();
    return m == 'GET' || m == 'HEAD' || m == 'PUT' || o.headers.containsKey('Idempotency-Key');
  }

  Duration delayFor(int attempt) {
    final ms = baseDelay.inMilliseconds * math.pow(2, attempt);
    final jitter = 1 + (_random.nextDouble() * 0.6 - 0.3);
    return Duration(milliseconds: (ms * jitter).round());
  }

  @override
  Future<void> onError(DioException err, ErrorInterceptorHandler handler) async {
    final o = err.requestOptions;
    final attempt = (o.extra[_attemptKey] as int?) ?? 0;
    if (attempt >= maxRetries || !isRetryable(err) || !isSafeToRepeat(o)) {
      return handler.next(err);
    }
    await Future<void>.delayed(delayFor(attempt));
    o.extra[_attemptKey] = attempt + 1;
    try {
      handler.resolve(await dio.fetch<Object?>(o));
    } on DioException catch (e) {
      handler.next(e);
    }
  }
}
