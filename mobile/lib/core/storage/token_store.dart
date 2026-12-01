import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Where the device token lives. An interface so tests can use memory.
abstract class TokenStore {
  Future<String?> read();
  Future<void> write(String token);
}

class SecureTokenStore implements TokenStore {
  SecureTokenStore([FlutterSecureStorage? storage]) : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;
  static const _key = 'device_token';
  String? _cached;

  @override
  Future<String?> read() async => _cached ??= await _storage.read(key: _key);

  @override
  Future<void> write(String token) async {
    _cached = token;
    await _storage.write(key: _key, value: token);
  }
}

class MemoryTokenStore implements TokenStore {
  String? token;

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String token) async => this.token = token;
}
