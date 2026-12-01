import 'dart:async';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';

import '../../editor/document.dart';
import '../../editor/renderer.dart';
import '../../l10n/app_localizations.dart';
import '../scenes/background_sheet.dart';
import 'session.dart';
import 'text_sheet.dart';

class EditorScreen extends ConsumerWidget {
  const EditorScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    final session = ref.watch(sessionProvider);
    final ctrl = ref.read(sessionProvider.notifier);
    final selected = session.selected;

    return Scaffold(
      appBar: AppBar(
        title: Text(l.editorTitle),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 8),
            child: FilledButton.icon(
              icon: const Icon(Icons.download),
              label: Text(l.export),
              onPressed: () {
                ctrl.select(null);
                unawaited(context.push('/export'));
              },
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: '1:1', label: Text('1:1')),
                ButtonSegment(value: '4:5', label: Text('4:5')),
                ButtonSegment(value: '9:16', label: Text('9:16')),
              ],
              selected: {session.document.aspect},
              onSelectionChanged: (s) => ctrl.setAspect(s.first),
            ),
          ),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Center(
                child: AspectRatio(aspectRatio: session.document.aspectValue, child: const EditorCanvas()),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(8),
            child: Text(l.layerHint, style: Theme.of(context).textTheme.bodySmall, textAlign: TextAlign.center),
          ),
          if (selected is ProductLayer) _ShadowRow(layer: selected),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                children: [
                  _ToolButton(
                    icon: Icons.wallpaper,
                    label: l.background,
                    onTap: () => showModalBottomSheet<void>(
                      context: context,
                      isScrollControlled: true,
                      showDragHandle: true,
                      builder: (_) => const BackgroundSheet(),
                    ),
                  ),
                  _ToolButton(
                    icon: Icons.text_fields,
                    label: l.text,
                    onTap: () async {
                      final layer = selected is TextLayer ? selected : ctrl.addText(l.sampleText);
                      await showTextSheet(context, layer);
                    },
                  ),
                  _ToolButton(
                    icon: Icons.storefront_outlined,
                    label: l.logo,
                    onTap: () async {
                      final f = await ImagePicker().pickImage(source: ImageSource.gallery, maxWidth: 800, maxHeight: 800);
                      if (f != null) await ctrl.addLogo(await f.readAsBytes());
                    },
                  ),
                  _ToolButton(
                    icon: Icons.delete_outline,
                    label: l.delete,
                    onTap: selected == null || selected is ProductLayer ? null : ctrl.removeSelected,
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ShadowRow extends ConsumerWidget {
  const _ShadowRow({required this.layer});

  final ProductLayer layer;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Text('${l.shadow}:  '),
          SegmentedButton<ShadowMode>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: ShadowMode.none, icon: Icon(Icons.block)),
              ButtonSegment(value: ShadowMode.contact, icon: Icon(Icons.horizontal_rule)),
              ButtonSegment(value: ShadowMode.soft, icon: Icon(Icons.blur_on)),
            ],
            selected: {layer.shadow},
            onSelectionChanged: (s) => ref.read(sessionProvider.notifier).updateLayer(layer.copyWith(shadow: s.first)),
          ),
        ],
      ),
    );
  }
}

class _ToolButton extends StatelessWidget {
  const _ToolButton({required this.icon, required this.label, required this.onTap});

  final IconData icon;
  final String label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final color = onTap == null ? Theme.of(context).disabledColor : null;
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [Icon(icon, color: color), const SizedBox(height: 2), Text(label, style: TextStyle(color: color))],
        ),
      ),
    );
  }
}

/// The interactive canvas: tap to select, drag to move, pinch to resize, twist to rotate.
class EditorCanvas extends ConsumerStatefulWidget {
  const EditorCanvas({super.key});

  @override
  ConsumerState<EditorCanvas> createState() => _EditorCanvasState();
}

class _EditorCanvasState extends ConsumerState<EditorCanvas> {
  Layer? _start; // the layer as it was when the gesture began
  Offset _startFocal = Offset.zero;

  Layer? _hit(Offset p, Size size) {
    final s = ref.read(sessionProvider);
    for (final layer in s.document.layers.reversed) {
      final g = geometryOf(layer, size, s.images);
      if (g != null && g.contains(p)) return layer;
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final ctrl = ref.read(sessionProvider.notifier);
    return LayoutBuilder(
      builder: (context, box) {
        final size = box.biggest;
        return GestureDetector(
          onTapUp: (d) => ctrl.select(_hit(d.localPosition, size)?.id),
          onDoubleTapDown: (d) async {
            final layer = _hit(d.localPosition, size);
            if (layer is TextLayer) await showTextSheet(context, layer);
          },
          onScaleStart: (d) {
            final layer = _hit(d.localFocalPoint, size) ?? ref.read(sessionProvider).selected;
            _start = layer;
            _startFocal = d.localFocalPoint;
            if (layer != null) ctrl.select(layer.id);
          },
          onScaleUpdate: (d) {
            final start = _start;
            if (start == null) return;
            final delta = d.localFocalPoint - _startFocal;
            var updated = start.moved(
              x: (start.x + delta.dx / size.width).clamp(-0.2, 1.2),
              y: (start.y + delta.dy / size.height).clamp(-0.2, 1.2),
              rotation: start.rotation + d.rotation,
            );
            if (d.pointerCount > 1 && d.scale != 1) updated = updated.scaled(d.scale);
            ctrl.updateLayer(updated);
          },
          onScaleEnd: (_) => _start = null,
          child: ClipRect(
            child: CustomPaint(
              size: size,
              painter: _DocumentPainter(session.document, session.images, session.selectedId),
            ),
          ),
        );
      },
    );
  }
}

class _DocumentPainter extends CustomPainter {
  _DocumentPainter(this.doc, this.images, this.selectedId);

  final EditorDocument doc;
  final Map<String, ui.Image> images;
  final String? selectedId;

  @override
  void paint(Canvas canvas, Size size) {
    paintDocument(canvas, size, doc, images);
    final selected = doc.layers.where((l) => l.id == selectedId).firstOrNull;
    if (selected == null) return;
    final g = geometryOf(selected, size, images);
    if (g == null) return;
    canvas.save();
    canvas.translate(g.center.dx, g.center.dy);
    canvas.rotate(g.rotation);
    final r = Rect.fromCenter(center: Offset.zero, width: g.size.width + 8, height: g.size.height + 8);
    final dash = Paint()
      ..color = const Color(0xFF0E7C5A)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2;
    canvas.drawRRect(RRect.fromRectAndRadius(r, const Radius.circular(4)), dash);
    for (final c in [r.topLeft, r.topRight, r.bottomLeft, r.bottomRight]) {
      canvas.drawCircle(c, 5, Paint()..color = const Color(0xFF0E7C5A));
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(_DocumentPainter old) =>
      old.doc != doc || old.images != images || old.selectedId != selectedId;
}
