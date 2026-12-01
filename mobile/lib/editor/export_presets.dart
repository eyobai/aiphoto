/// Export sizes, mirroring backend/app/compositing/presets.py.
library;

import 'dart:math' as math;
import 'dart:ui' as ui;

import 'document.dart';

enum ExportPreset {
  instagramSquare('instagram_square', 1080, 1080),
  instagramPortrait('instagram_portrait', 1080, 1350),
  story('story', 1080, 1920),
  telegram('telegram', 1024, 1280),
  marketplaceWhite('marketplace_white', 2000, 2000);

  const ExportPreset(this.slug, this.width, this.height);

  final String slug;
  final int width;
  final int height;

  double get aspect => width / height;
}

/// Re-fit a document designed at one aspect ratio to another.
///
/// Positions are fractions of the canvas, so they carry over. Sizes are fractions of the canvas
/// width; when the target is relatively shorter, they shrink so every layer keeps the share of the
/// canvas *height* it had in the design (nothing grows off the bottom).
EditorDocument adaptToAspect(EditorDocument doc, double targetAspect) {
  final f = math.min(1.0, doc.aspectValue / targetAspect);
  if (f == 1.0) return doc;
  return doc.copyWith(layers: [for (final l in doc.layers) l.scaled(f)]);
}

/// Marketplace format: product only, centred, 85% of the frame, pure white, no shadow.
EditorDocument marketplaceDocument(EditorDocument doc, Map<String, ui.Image> images) {
  final product = doc.product;
  if (product == null) return doc.copyWith(background: BackgroundSpec.white, layers: const []);
  final img = images[product.image.key];
  final ratio = img == null ? 1.0 : img.width / img.height; // product aspect
  final width = ratio >= 1 ? 0.85 : 0.85 * ratio;
  return EditorDocument(
    aspect: '1:1',
    background: BackgroundSpec.white,
    layers: [product.copyWith(x: 0.5, y: 0.5, rotation: 0, width: width, shadow: ShadowMode.none)],
  );
}

EditorDocument documentForPreset(EditorDocument doc, ExportPreset preset, Map<String, ui.Image> images) =>
    preset == ExportPreset.marketplaceWhite ? marketplaceDocument(doc, images) : adaptToAspect(doc, preset.aspect);
