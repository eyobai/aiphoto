import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../editor/document.dart';
import '../../editor/renderer.dart';
import '../../l10n/app_localizations.dart';
import 'session.dart';

const textColors = [
  Color(0xFF111111), Color(0xFFFFFFFF), Color(0xFF0E7C5A), Color(0xFFD62828), Color(0xFFF7B801),
  Color(0xFF1D4ED8), Color(0xFF7C3AED), Color(0xFFEC4899),
];

Future<void> showTextSheet(BuildContext context, TextLayer layer) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  showDragHandle: true,
  builder: (_) => Padding(
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: TextSheet(layerId: layer.id),
  ),
);

class TextSheet extends ConsumerStatefulWidget {
  const TextSheet({super.key, required this.layerId});

  final String layerId;

  @override
  ConsumerState<TextSheet> createState() => _TextSheetState();
}

class _TextSheetState extends ConsumerState<TextSheet> {
  late final TextEditingController _text;

  TextLayer? get _layer =>
      ref.read(sessionProvider).document.layers.whereType<TextLayer>().where((l) => l.id == widget.layerId).firstOrNull;

  @override
  void initState() {
    super.initState();
    _text = TextEditingController(text: _layer?.text ?? '');
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  void _update(TextLayer Function(TextLayer) change) {
    final l = _layer;
    if (l != null) ref.read(sessionProvider.notifier).updateLayer(change(l));
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    ref.watch(sessionProvider); // rebuild when the layer changes
    final layer = _layer;
    if (layer == null) return const SizedBox.shrink();
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          TextField(
            controller: _text,
            autofocus: true,
            minLines: 1,
            maxLines: 3,
            style: const TextStyle(fontFamily: 'NotoSansEthiopic', fontFamilyFallback: fontFallback, fontSize: 18),
            decoration: InputDecoration(hintText: l.typeHere, border: const OutlineInputBorder()),
            onChanged: (v) => _update((t) => t.copyWith(text: v.isEmpty ? ' ' : v)),
          ),
          const SizedBox(height: 12),
          Text(l.font, style: Theme.of(context).textTheme.labelLarge),
          const SizedBox(height: 4),
          SizedBox(
            height: 44,
            child: ListView(
              scrollDirection: Axis.horizontal,
              children: [
                for (final (family, _) in editorFonts)
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text('አበበ Abc', style: TextStyle(fontFamily: family, fontFamilyFallback: fontFallback)),
                      selected: layer.font == family,
                      onSelected: (_) => _update((t) => t.copyWith(font: family)),
                    ),
                  ),
              ],
            ),
          ),
          Row(
            children: [
              FilterChip(
                label: Text(l.bold),
                selected: layer.bold,
                onSelected: (v) => _update((t) => t.copyWith(bold: v)),
              ),
              const SizedBox(width: 8),
              FilterChip(
                label: Text(l.textBackground),
                selected: layer.background != null,
                onSelected: (v) => _update(
                  (t) => v
                      ? t.copyWith(
                          background: const Color(0xFFD62828),
                          color: const Color(0xFFFFFFFF),
                        )
                      : t.copyWith(clearBackground: true),
                ),
              ),
              Expanded(
                child: Slider(
                  value: layer.size.clamp(0.02, 0.2),
                  min: 0.02,
                  max: 0.2,
                  label: l.size,
                  onChanged: (v) => _update((t) => t.copyWith(size: v)),
                ),
              ),
            ],
          ),
          Text(l.color, style: Theme.of(context).textTheme.labelLarge),
          const SizedBox(height: 6),
          _Swatches(selected: layer.color, onPick: (c) => _update((t) => t.copyWith(color: c))),
          if (layer.background != null) ...[
            const SizedBox(height: 10),
            Text(l.textBackground, style: Theme.of(context).textTheme.labelLarge),
            const SizedBox(height: 6),
            _Swatches(selected: layer.background!, onPick: (c) => _update((t) => t.copyWith(background: c))),
          ],
        ],
      ),
    );
  }
}

class _Swatches extends StatelessWidget {
  const _Swatches({required this.selected, required this.onPick});

  final Color selected;
  final ValueChanged<Color> onPick;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 10,
      runSpacing: 10,
      children: [
        for (final c in textColors)
          GestureDetector(
            onTap: () => onPick(c),
            child: Container(
              width: 34,
              height: 34,
              decoration: BoxDecoration(
                color: c,
                shape: BoxShape.circle,
                border: Border.all(
                  color: c == selected ? Theme.of(context).colorScheme.primary : const Color(0xFFBDBDBD),
                  width: c == selected ? 3 : 1,
                ),
              ),
            ),
          ),
      ],
    );
  }
}
