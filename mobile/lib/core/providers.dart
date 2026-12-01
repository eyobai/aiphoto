import 'dart:ui' show Locale;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../features/cutout/segmenter.dart';
import 'api/api_client.dart';
import 'api/models.dart';
import 'config.dart';
import 'storage/token_store.dart';

final tokenStoreProvider = Provider<TokenStore>((ref) => SecureTokenStore());

final apiClientProvider = Provider<ApiClient>(
  (ref) => ApiClient(baseUrl: apiBaseUrl, tokens: ref.watch(tokenStoreProvider)),
);

/// The current account (plan, credits). Refresh after spending credits.
final meProvider = FutureProvider<Me>((ref) => ref.watch(apiClientProvider).me());

final scenePresetsProvider = FutureProvider<List<ScenePreset>>(
  (ref) => ref.watch(apiClientProvider).scenePresets(),
);

final cutoutServiceProvider = Provider<CutoutService>(
  (ref) => CutoutService([MlKitSegmenter(), ServerSegmenter(ref.watch(apiClientProvider))]),
);

final sharedPreferencesProvider = Provider<SharedPreferences>(
  (ref) => throw UnimplementedError('overridden in main()'),
);

/// null = follow the phone's language.
class LocaleController extends Notifier<Locale?> {
  static const _key = 'locale';

  @override
  Locale? build() {
    final code = ref.watch(sharedPreferencesProvider).getString(_key);
    return code == null ? null : Locale(code);
  }

  Future<void> set(Locale locale) async {
    state = locale;
    await ref.read(sharedPreferencesProvider).setString(_key, locale.languageCode);
  }
}

final localeProvider = NotifierProvider<LocaleController, Locale?>(LocaleController.new);
