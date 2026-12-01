import 'package:material_ui/material_ui.dart';
import 'package:cupertino_ui/cupertino_ui.dart' show GlobalCupertinoLocalizations;
import 'package:flutter_localizations/flutter_localizations.dart' show GlobalWidgetsLocalizations;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'core/api/models.dart';
import 'core/providers.dart';
import 'features/cutout/cutout_screen.dart';
import 'features/editor/editor_screen.dart';
import 'features/export/export_screen.dart';
import 'features/home/home_screen.dart';
import 'l10n/app_localizations.dart';

final _router = GoRouter(
  routes: [
    GoRoute(path: '/', builder: (_, _) => const HomeScreen()),
    GoRoute(path: '/cutout', builder: (_, state) => CutoutScreen(sourcePath: state.extra! as String)),
    GoRoute(path: '/editor', builder: (_, _) => const EditorScreen()),
    GoRoute(path: '/export', builder: (_, _) => const ExportScreen()),
  ],
);

ThemeData buildTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: const Color(0xFF0E7C5A));
  return ThemeData(
    colorScheme: scheme,
    useMaterial3: true,
    // Latin first, Ge'ez fallback: every screen renders English and Amharic correctly.
    fontFamily: 'NotoSans',
    fontFamilyFallback: const ['NotoSansEthiopic'],
    visualDensity: VisualDensity.standard,
  );
}

class AiPhotoApp extends ConsumerWidget {
  const AiPhotoApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return MaterialApp.router(
      onGenerateTitle: (c) => AppLocalizations.of(c).appTitle,
      theme: buildTheme(),
      locale: ref.watch(localeProvider),
      supportedLocales: AppLocalizations.supportedLocales,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      routerConfig: _router,
      debugShowCheckedModeBanner: false,
    );
  }
}

/// A seller-friendly message for any error.
String errorMessage(BuildContext context, Object error) {
  final l = AppLocalizations.of(context);
  return switch (error) {
    Offline() => l.offline,
    NotEnoughCredits() => l.notEnoughCredits,
    RateLimited() => l.rateLimited,
    JobFailed(code: 'content_rejected') => '${l.contentRejected} ${l.creditsRefunded}',
    JobFailed(code: 'insufficient_credits') => l.notEnoughCredits,
    JobFailed(code: 'rate_limited') => l.rateLimited,
    JobFailed() => '${l.genericError} ${l.creditsRefunded}',
    _ => l.genericError,
  };
}

void showError(BuildContext context, Object error) {
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errorMessage(context, error))));
}
