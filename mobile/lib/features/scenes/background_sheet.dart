import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app.dart';
import '../../core/api/api_client.dart';
import '../../core/api/models.dart';
import '../../core/providers.dart';
import '../../core/upload/uploader.dart';
import '../../editor/document.dart';
import '../../l10n/app_localizations.dart';
import '../editor/session.dart';

const solidColors = [
  Color(0xFFFFFFFF), Color(0xFFF5F0E8), Color(0xFFE8E8E8), Color(0xFF1F1F1F), Color(0xFF0E7C5A),
  Color(0xFF1F6F5C), Color(0xFFF7B801), Color(0xFFD62828), Color(0xFF1D4ED8), Color(0xFFFADADD),
  Color(0xFFDCEFE6), Color(0xFF3A2E2A),
];

final gradients = <BackgroundSpec>[
  BackgroundSpec.linear(const Color(0xFFFDFBFB), const Color(0xFFE2D1C3)),
  BackgroundSpec.linear(const Color(0xFFE0EAFC), const Color(0xFFCFDEF3)),
  BackgroundSpec.linear(const Color(0xFFFFF1EB), const Color(0xFFACE0F9)),
  BackgroundSpec.linear(const Color(0xFFF6D365), const Color(0xFFFDA085)),
  BackgroundSpec.linear(const Color(0xFF0E7C5A), const Color(0xFF0B3D2E)),
  BackgroundSpec.radial(const Color(0xFFFFFFFF), const Color(0xFFD9D9D9)),
  BackgroundSpec.radial(const Color(0xFF3A3A3A), const Color(0xFF0D0D0D)),
  BackgroundSpec.radial(const Color(0xFFFFF8E1), const Color(0xFFF7B801)),
];

class BackgroundSheet extends ConsumerStatefulWidget {
  const BackgroundSheet({super.key});

  @override
  ConsumerState<BackgroundSheet> createState() => _BackgroundSheetState();
}

class _BackgroundSheetState extends ConsumerState<BackgroundSheet> {
  final _prompt = TextEditingController();
  String? _preset;
  bool _generating = false;

  @override
  void dispose() {
    _prompt.dispose();
    super.dispose();
  }

  Future<void> _generate() async {
    final api = ref.read(apiClientProvider);
    final aspect = ref.read(sessionProvider).document.aspect;
    setState(() => _generating = true);
    try {
      final job = await JobPoller(api).wait(
        await api.createScene(
          preset: _preset,
          prompt: _prompt.text,
          aspectRatio: aspect,
          // A new seed per tap gives a new picture; the key makes retries of this tap free.
          seed: math.Random().nextInt(1 << 31),
          idempotencyKey: ApiClient.newIdempotencyKey(),
        ),
      );
      final bytes = await api.download(job.resultUrl!);
      await ref
          .read(sessionProvider.notifier)
          .setBackgroundImage(bytes, ImageRef(assetId: job.resultAssetId, url: job.resultUrl));
      ref.invalidate(meProvider); // credits changed
      if (mounted) Navigator.of(context).pop();
    } catch (e) {
      ref.invalidate(meProvider); // a refund may have happened
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _generating = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final ctrl = ref.read(sessionProvider.notifier);
    final presets = ref.watch(scenePresetsProvider);
    final lang = Localizations.localeOf(context).languageCode;
    final canGenerate = !_generating && (_preset != null || _prompt.text.trim().isNotEmpty);

    return DefaultTabController(
      length: 3,
      child: SizedBox(
        height: MediaQuery.sizeOf(context).height * 0.6,
        child: Column(
          children: [
            TabBar(tabs: [Tab(text: l.colors), Tab(text: l.gradients), Tab(text: l.aiScene)]),
            Expanded(
              child: TabBarView(
                children: [
                  _Grid(
                    children: [
                      for (final c in solidColors)
                        _Swatch(decoration: BoxDecoration(color: c), onTap: () => ctrl.setBackground(BackgroundSpec.solid(c))),
                    ],
                  ),
                  _Grid(
                    children: [
                      for (final g in gradients)
                        _Swatch(
                          decoration: BoxDecoration(
                            gradient: g.kind == BackgroundKind.radial
                                ? RadialGradient(colors: g.colors)
                                : LinearGradient(colors: g.colors, begin: Alignment.topCenter, end: Alignment.bottomCenter),
                          ),
                          onTap: () => ctrl.setBackground(g),
                        ),
                    ],
                  ),
                  ListView(
                    padding: EdgeInsets.fromLTRB(16, 12, 16, 16 + MediaQuery.viewInsetsOf(context).bottom),
                    children: [
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final p in presets.value ?? const <ScenePreset>[])
                            ChoiceChip(
                              label: Text(p.name(lang)),
                              selected: _preset == p.slug,
                              onSelected: (v) => setState(() => _preset = v ? p.slug : null),
                            ),
                        ],
                      ),
                      if (presets.isLoading) const LinearProgressIndicator(),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _prompt,
                        maxLength: 300,
                        decoration: InputDecoration(hintText: l.describeScene, border: const OutlineInputBorder()),
                        onChanged: (_) => setState(() {}),
                      ),
                      const SizedBox(height: 8),
                      if (_generating) ...[
                        const LinearProgressIndicator(),
                        const SizedBox(height: 8),
                        Text(l.generating, textAlign: TextAlign.center),
                      ] else
                        FilledButton.icon(
                          icon: const Icon(Icons.auto_awesome),
                          label: Text(l.generate(1)),
                          onPressed: canGenerate ? _generate : null,
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Grid extends StatelessWidget {
  const _Grid({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => GridView.count(
    crossAxisCount: 4,
    padding: const EdgeInsets.all(16),
    mainAxisSpacing: 12,
    crossAxisSpacing: 12,
    children: children,
  );
}

class _Swatch extends StatelessWidget {
  const _Swatch({required this.decoration, required this.onTap});

  final BoxDecoration decoration;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => InkWell(
    onTap: onTap,
    borderRadius: BorderRadius.circular(12),
    child: Ink(
      decoration: decoration.copyWith(
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: const Color(0xFFD0D0D0)),
      ),
    ),
  );
}
