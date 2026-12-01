import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';

import '../../core/config.dart';
import '../../core/providers.dart';
import '../../l10n/app_localizations.dart';

class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  Future<void> _pick(BuildContext context, ImageSource source) async {
    // Let the picker do a first downscale (fast, native) so we never hold a 12 MP photo in Dart.
    final file = await ImagePicker().pickImage(
      source: source,
      maxWidth: maxPhotoSide * 1.5,
      maxHeight: maxPhotoSide * 1.5,
      imageQuality: 95,
      requestFullMetadata: false,
    );
    if (file != null && context.mounted) await context.push('/cutout', extra: file.path);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    final me = ref.watch(meProvider);
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Text(l.appTitle),
        actions: [
          if (me.value case final m?)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: Chip(avatar: const Icon(Icons.auto_awesome, size: 18), label: Text(l.credits(m.credits))),
            ),
          PopupMenuButton<String>(
            icon: const Icon(Icons.translate),
            tooltip: l.language,
            onSelected: (code) => ref.read(localeProvider.notifier).set(Locale(code)),
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'am', child: Text('አማርኛ')),
              PopupMenuItem(value: 'en', child: Text('English')),
            ],
          ),
        ],
      ),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Spacer(),
              Icon(Icons.photo_camera_outlined, size: 96, color: theme.colorScheme.primary),
              const SizedBox(height: 24),
              Text(l.homeHeadline, textAlign: TextAlign.center, style: theme.textTheme.titleLarge),
              const Spacer(),
              FilledButton.icon(
                style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
                icon: const Icon(Icons.photo_camera),
                label: Text(l.takePhoto),
                onPressed: () => _pick(context, ImageSource.camera),
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(56)),
                icon: const Icon(Icons.photo_library_outlined),
                label: Text(l.chooseFromGallery),
                onPressed: () => _pick(context, ImageSource.gallery),
              ),
              const SizedBox(height: 24),
            ],
          ),
        ),
      ),
    );
  }
}
