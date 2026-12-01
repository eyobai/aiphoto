/// Draws an [EditorDocument] at any size. The on-screen editor and the export use this same code,
/// so what the seller sees is exactly what gets saved.
library;

import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';

import 'document.dart';

/// Ge'ez first so Amharic always renders, Latin second.
const fontFallback = ['NotoSansEthiopic', 'NotoSans'];

/// Fonts offered in the text editor: (family, label, script hint).
const editorFonts = <(String, String)>[
  ('NotoSansEthiopic', 'Noto Sans Ethiopic'),
  ('NotoSerifEthiopic', 'Noto Serif Ethiopic'),
  ('AbyssinicaSIL', 'Abyssinica SIL'),
  ('NotoSans', 'Noto Sans'),
  ('BebasNeue', 'Bebas Neue'),
];

class Watermark {
  const Watermark(this.text);
  final String text;
}

/// Size and position of each layer on a canvas of a given size. Used for drawing and hit testing.
class LayerGeometry {
  LayerGeometry(this.layer, this.center, this.size, this.rotation, [this.textPainter]);

  final Layer layer;
  final Offset center;
  final Size size;
  final double rotation;
  final TextPainter? textPainter;

  Rect get rect => Rect.fromCenter(center: center, width: size.width, height: size.height);

  /// True if [point] is inside the (rotated) layer, with [slop] extra pixels for small layers.
  bool contains(Offset point, {double slop = 12}) {
    final d = point - center;
    final c = math.cos(-rotation), s = math.sin(-rotation);
    final local = Offset(d.dx * c - d.dy * s, d.dx * s + d.dy * c);
    return local.dx.abs() <= size.width / 2 + slop && local.dy.abs() <= size.height / 2 + slop;
  }
}

TextPainter layoutText(TextLayer t, Size canvas) {
  final style = TextStyle(
    fontFamily: t.font,
    fontFamilyFallback: fontFallback,
    fontSize: t.size * canvas.width,
    fontWeight: t.bold ? FontWeight.w700 : FontWeight.w400,
    color: t.color,
    height: 1.2,
  );
  final painter = TextPainter(
    text: TextSpan(text: t.text, style: style),
    textAlign: switch (t.align) {
      TextAlignment.left => TextAlign.left,
      TextAlignment.center => TextAlign.center,
      TextAlignment.right => TextAlign.right,
    },
    textDirection: TextDirection.ltr,
  )..layout(maxWidth: canvas.width * 0.92);
  return painter;
}

EdgeInsets textPadding(TextLayer t, Size canvas) =>
    t.background == null ? EdgeInsets.zero : EdgeInsets.symmetric(horizontal: t.size * canvas.width * 0.45, vertical: t.size * canvas.width * 0.2);

LayerGeometry? geometryOf(Layer layer, Size canvas, Map<String, ui.Image> images) {
  final center = Offset(layer.x * canvas.width, layer.y * canvas.height);
  switch (layer) {
    case ProductLayer(:final image, :final width):
    case LogoLayer(:final image, :final width):
      final img = images[image.key];
      if (img == null) return null;
      final w = width * canvas.width;
      return LayerGeometry(layer, center, Size(w, w * img.height / img.width), layer.rotation);
    case TextLayer():
      final tp = layoutText(layer, canvas);
      final pad = textPadding(layer, canvas);
      return LayerGeometry(layer, center, Size(tp.width + pad.horizontal, tp.height + pad.vertical), layer.rotation, tp);
  }
}

void paintBackground(Canvas canvas, Size size, BackgroundSpec bg, Map<String, ui.Image> images) {
  final rect = Offset.zero & size;
  switch (bg.kind) {
    case BackgroundKind.solid:
      canvas.drawRect(rect, Paint()..color = bg.primary);
    case BackgroundKind.linear:
      final a = bg.angle * math.pi / 180;
      final d = Offset(math.cos(a), math.sin(a));
      final half = (size.width / 2 * d.dx).abs() + (size.height / 2 * d.dy).abs();
      final c = rect.center;
      canvas.drawRect(
        rect,
        Paint()..shader = ui.Gradient.linear(c - d * half, c + d * half, bg.colors.take(2).toList()),
      );
    case BackgroundKind.radial:
      canvas.drawRect(
        rect,
        Paint()
          ..shader = ui.Gradient.radial(rect.center, size.longestSide * 0.71, bg.colors.take(2).toList()),
      );
    case BackgroundKind.image:
      final img = bg.image == null ? null : images[bg.image!.key];
      if (img == null) {
        canvas.drawRect(rect, Paint()..color = const Color(0xFFEFEFEF));
        return;
      }
      // Cover-fit, centred: never stretched (same as the backend).
      final src = Size(img.width.toDouble(), img.height.toDouble());
      final fitted = applyBoxFit(BoxFit.cover, src, size);
      final srcRect = Alignment.center.inscribe(fitted.source, Offset.zero & src);
      canvas.drawImageRect(img, srcRect, rect, Paint()..filterQuality = FilterQuality.high);
  }
}

void _paintContactShadow(Canvas canvas, Rect box) {
  final w = box.width, h = box.height;
  final bottom = box.bottom;
  // Wide soft shadow plus a tight core where the product touches the surface.
  canvas.drawOval(
    Rect.fromCenter(center: Offset(box.center.dx, bottom - h * 0.012), width: w * 0.96, height: math.max(6, h * 0.09)),
    Paint()
      ..color = const Color(0x55000000)
      ..maskFilter = MaskFilter.blur(BlurStyle.normal, math.max(2, h * 0.03)),
  );
  canvas.drawOval(
    Rect.fromCenter(center: Offset(box.center.dx, bottom - h * 0.004), width: w * 0.76, height: math.max(3, h * 0.03)),
    Paint()
      ..color = const Color(0x4D000000)
      ..maskFilter = MaskFilter.blur(BlurStyle.normal, math.max(1, h * 0.008)),
  );
}

void _paintSoftShadow(Canvas canvas, ui.Image img, Rect box) {
  final size = box.longestSide;
  canvas.saveLayer(box.inflate(size * 0.2), Paint());
  canvas.drawImageRect(
    img,
    Rect.fromLTWH(0, 0, img.width.toDouble(), img.height.toDouble()),
    box.shift(Offset(size * 0.015, size * 0.03)),
    Paint()
      ..colorFilter = const ColorFilter.mode(Color(0x59000000), BlendMode.srcIn)
      ..imageFilter = ui.ImageFilter.blur(sigmaX: size * 0.025, sigmaY: size * 0.025),
  );
  canvas.restore();
}

void paintDocument(
  Canvas canvas,
  Size size,
  EditorDocument doc,
  Map<String, ui.Image> images, {
  Watermark? watermark,
}) {
  canvas.save();
  canvas.clipRect(Offset.zero & size);
  paintBackground(canvas, size, doc.background, images);
  for (final layer in doc.layers) {
    final g = geometryOf(layer, size, images);
    if (g == null) continue;
    canvas.save();
    canvas.translate(g.center.dx, g.center.dy);
    canvas.rotate(g.rotation);
    final local = Rect.fromCenter(center: Offset.zero, width: g.size.width, height: g.size.height);
    switch (layer) {
      case ProductLayer(:final image, :final shadow):
        final img = images[image.key]!;
        if (shadow == ShadowMode.contact) _paintContactShadow(canvas, local);
        if (shadow == ShadowMode.soft) _paintSoftShadow(canvas, img, local);
        _drawImage(canvas, img, local);
      case LogoLayer(:final image):
        _drawImage(canvas, images[image.key]!, local);
      case TextLayer():
        if (layer.background != null) {
          canvas.drawRRect(
            RRect.fromRectAndRadius(local, Radius.circular(local.height * 0.3)),
            Paint()..color = layer.background!,
          );
        }
        final tp = g.textPainter!;
        tp.paint(canvas, Offset(-tp.width / 2, -tp.height / 2));
    }
    canvas.restore();
  }
  if (watermark != null) _paintWatermark(canvas, size, watermark);
  canvas.restore();
}

void _drawImage(Canvas canvas, ui.Image img, Rect dst) {
  canvas.drawImageRect(
    img,
    Rect.fromLTWH(0, 0, img.width.toDouble(), img.height.toDouble()),
    dst,
    Paint()..filterQuality = FilterQuality.high,
  );
}

void _paintWatermark(Canvas canvas, Size size, Watermark wm) {
  final fontSize = size.width * 0.028;
  final tp = TextPainter(
    text: TextSpan(
      text: wm.text,
      style: TextStyle(
        fontFamily: 'NotoSans',
        fontFamilyFallback: fontFallback,
        fontSize: fontSize,
        fontWeight: FontWeight.w700,
        color: const Color(0xCCFFFFFF),
        shadows: const [Shadow(color: Color(0x66000000), blurRadius: 4)],
      ),
    ),
    textDirection: TextDirection.ltr,
  )..layout();
  final margin = size.width * 0.03;
  tp.paint(canvas, Offset(size.width - tp.width - margin, size.height - tp.height - margin));
}

/// Render the document to an image of exactly [width] x [height] pixels.
Future<ui.Image> renderDocument(
  EditorDocument doc,
  Map<String, ui.Image> images,
  int width,
  int height, {
  Watermark? watermark,
}) {
  final recorder = ui.PictureRecorder();
  final size = Size(width.toDouble(), height.toDouble());
  paintDocument(Canvas(recorder, Offset.zero & size), size, doc, images, watermark: watermark);
  return recorder.endRecording().toImage(width, height);
}

Future<Uint8List> encodePng(ui.Image image) async {
  final data = await image.toByteData(format: ui.ImageByteFormat.png);
  return data!.buffer.asUint8List();
}
