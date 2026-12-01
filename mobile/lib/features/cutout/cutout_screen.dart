import 'dart:async';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app.dart';
import '../../core/providers.dart';
import '../../l10n/app_localizations.dart';
import '../editor/session.dart';
import 'mask.dart';
import 'photo.dart';

/// Prepares the photo, cuts the product out (phone first, server fallback), then lets the seller
/// fix the edges with an erase/restore brush.
class CutoutScreen extends ConsumerStatefulWidget {
  const CutoutScreen({super.key, required this.sourcePath});

  final String sourcePath;

  @override
  ConsumerState<CutoutScreen> createState() => _CutoutScreenState();
}

class _CutoutScreenState extends ConsumerState<CutoutScreen> {
  Object? _error;
  bool _busy = true;

  @override
  void initState() {
    super.initState();
    unawaited(_run());
  }

  Future<void> _run() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final photo = await preparePhoto(widget.sourcePath);
      final (mask, segmenter) = await ref.read(cutoutServiceProvider).cutout(photo);
      ref.read(sessionProvider.notifier).startCutout(photo, mask, segmenter);
      if (mounted) setState(() => _busy = false);
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    if (_busy) {
      return Scaffold(
        appBar: AppBar(),
        body: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [const CircularProgressIndicator(), const SizedBox(height: 16), Text(l.findingProduct)],
          ),
        ),
      );
    }
    if (_error != null) {
      return Scaffold(
        appBar: AppBar(),
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.error_outline, size: 48),
                const SizedBox(height: 12),
                Text(l.cutoutFailed, textAlign: TextAlign.center),
                const SizedBox(height: 4),
                Text(errorMessage(context, _error!), textAlign: TextAlign.center),
                const SizedBox(height: 16),
                FilledButton(onPressed: _run, child: Text(l.retry)),
              ],
            ),
          ),
        ),
      );
    }
    return const TouchUpView();
  }
}

class TouchUpView extends ConsumerStatefulWidget {
  const TouchUpView({super.key});

  @override
  ConsumerState<TouchUpView> createState() => _TouchUpViewState();
}

class _TouchUpViewState extends ConsumerState<TouchUpView> {
  final _history = MaskHistory();
  bool _restore = false;
  double _brush = 28; // screen pixels
  final List<Offset> _stroke = []; // in image pixels
  ui.Image? _preview;
  bool _rendering = false;

  @override
  void initState() {
    super.initState();
    unawaited(_renderPreview());
  }

  @override
  void dispose() {
    _preview?.dispose();
    super.dispose();
  }

  Future<void> _renderPreview() async {
    final s = ref.read(sessionProvider);
    final photo = s.photo!, mask = s.mask!;
    if (_rendering) return;
    _rendering = true;
    final rgba = Uint8List.fromList(photo.rgba);
    for (var i = 0; i < mask.alpha.length; i++) {
      rgba[i * 4 + 3] = mask.alpha[i];
    }
    final img = await imageFromRgba(rgba, photo.width, photo.height);
    _rendering = false;
    if (!mounted) {
      img.dispose();
      return;
    }
    setState(() {
      _preview?.dispose();
      _preview = img;
    });
  }

  void _endStroke(double scale) {
    if (_stroke.isEmpty) return;
    final session = ref.read(sessionProvider.notifier);
    final mask = ref.read(sessionProvider).mask!;
    _history.push(mask);
    final edited = mask.copy()..stroke(List.of(_stroke), _brush / scale, restore: _restore);
    session.setMask(edited);
    setState(_stroke.clear);
    unawaited(_renderPreview());
  }

  void _undo() {
    final prev = _history.pop();
    if (prev == null) return;
    ref.read(sessionProvider.notifier).setMask(prev);
    setState(() {});
    unawaited(_renderPreview());
  }

  Future<void> _next() async {
    final ok = await ref.read(sessionProvider.notifier).commitCutout();
    if (!mounted) return;
    if (ok) {
      await context.push('/editor');
    } else {
      showError(context, StateError('empty cut-out'));
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final photo = ref.watch(sessionProvider).photo!;
    return Scaffold(
      appBar: AppBar(
        title: Text(l.touchUpTitle),
        actions: [
          IconButton(onPressed: _history.canUndo ? _undo : null, icon: const Icon(Icons.undo), tooltip: l.undo),
          Padding(
            padding: const EdgeInsets.only(right: 8),
            child: FilledButton(onPressed: _next, child: Text(l.next)),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
            child: Text(l.touchUpHint, style: Theme.of(context).textTheme.bodySmall, textAlign: TextAlign.center),
          ),
          Expanded(
            child: LayoutBuilder(
              builder: (context, box) {
                final scale = [box.maxWidth / photo.width, box.maxHeight / photo.height].reduce((a, b) => a < b ? a : b);
                final size = Size(photo.width * scale, photo.height * scale);
                return Center(
                  child: SizedBox.fromSize(
                    size: size,
                    child: GestureDetector(
                      onPanStart: (d) => setState(() => _stroke.add(d.localPosition / scale)),
                      onPanUpdate: (d) => setState(() => _stroke.add(d.localPosition / scale)),
                      onPanEnd: (_) => _endStroke(scale),
                      child: CustomPaint(
                        painter: _TouchUpPainter(
                          preview: _preview,
                          stroke: List.of(_stroke), // a copy, so shouldRepaint sees the change
                          scale: scale,
                          brush: _brush,
                          restore: _restore,
                        ),
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Row(
                children: [
                  SegmentedButton<bool>(
                    segments: [
                      ButtonSegment(value: false, icon: const Icon(Icons.auto_fix_off), label: Text(l.erase)),
                      ButtonSegment(value: true, icon: const Icon(Icons.brush), label: Text(l.restore)),
                    ],
                    selected: {_restore},
                    onSelectionChanged: (s) => setState(() => _restore = s.first),
                  ),
                  Expanded(
                    child: Slider(
                      value: _brush,
                      min: 8,
                      max: 80,
                      label: l.brushSize,
                      onChanged: (v) => setState(() => _brush = v),
                    ),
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

class _TouchUpPainter extends CustomPainter {
  _TouchUpPainter({required this.preview, required this.stroke, required this.scale, required this.brush, required this.restore});

  final ui.Image? preview;
  final List<Offset> stroke;
  final double scale;
  final double brush;
  final bool restore;

  @override
  void paint(Canvas canvas, Size size) {
    // Checkerboard shows what is transparent.
    const cell = 12.0;
    final light = Paint()..color = const Color(0xFFFFFFFF);
    final dark = Paint()..color = const Color(0xFFE3E3E3);
    for (var y = 0.0; y < size.height; y += cell) {
      for (var x = 0.0; x < size.width; x += cell) {
        final odd = ((x / cell).floor() + (y / cell).floor()).isOdd;
        canvas.drawRect(Rect.fromLTWH(x, y, cell, cell), odd ? dark : light);
      }
    }
    if (preview != null) {
      canvas.drawImageRect(
        preview!,
        Rect.fromLTWH(0, 0, preview!.width.toDouble(), preview!.height.toDouble()),
        Offset.zero & size,
        Paint()..filterQuality = FilterQuality.medium,
      );
    }
    if (stroke.isNotEmpty) {
      final paint = Paint()
        ..color = (restore ? const Color(0xFF2E7D32) : const Color(0xFFD32F2F)).withValues(alpha: 0.45)
        ..strokeWidth = brush * 2
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round
        ..style = PaintingStyle.stroke;
      final path = Path()..moveTo(stroke.first.dx * scale, stroke.first.dy * scale);
      for (final p in stroke.skip(1)) {
        path.lineTo(p.dx * scale, p.dy * scale);
      }
      if (stroke.length == 1) path.lineTo(stroke.first.dx * scale + 0.1, stroke.first.dy * scale);
      canvas.drawPath(path, paint);
    }
  }

  @override
  bool shouldRepaint(_TouchUpPainter old) =>
      old.preview != preview || old.stroke.length != stroke.length || old.restore != restore || old.brush != brush;
}
