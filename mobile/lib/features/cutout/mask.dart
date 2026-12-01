import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' show Offset, Rect;

/// An 8-bit alpha mask (0 = background, 255 = product) the size of the photo.
///
/// Edited by the touch-up brush: erase lowers alpha, restore raises it, with a soft edge so brush
/// strokes don't look cut with scissors.
class CutoutMask {
  CutoutMask(this.width, this.height, Uint8List alpha) : alpha = alpha {
    if (alpha.length != width * height) {
      throw ArgumentError('mask is ${alpha.length} bytes, expected ${width * height}');
    }
  }

  factory CutoutMask.fromConfidence(int width, int height, List<double> confidence) {
    final a = Uint8List(width * height);
    for (var i = 0; i < a.length; i++) {
      a[i] = (confidence[i].clamp(0.0, 1.0) * 255).round();
    }
    return CutoutMask(width, height, a);
  }

  /// Alpha channel of an RGBA buffer (e.g. a server cut-out decoded with dart:ui).
  factory CutoutMask.fromRgba(int width, int height, Uint8List rgba) {
    final a = Uint8List(width * height);
    for (var i = 0; i < a.length; i++) {
      a[i] = rgba[i * 4 + 3];
    }
    return CutoutMask(width, height, a);
  }

  final int width;
  final int height;
  final Uint8List alpha;

  CutoutMask copy() => CutoutMask(width, height, Uint8List.fromList(alpha));

  bool get isEmpty => !alpha.any((v) => v > 8);

  /// Paint a soft round brush dab at [center] (in mask pixels).
  void dab(Offset center, double radius, {required bool restore, double hardness = 0.7}) {
    final r = radius.clamp(1.0, math.max(width, height).toDouble());
    final x0 = math.max(0, (center.dx - r).floor()), x1 = math.min(width - 1, (center.dx + r).ceil());
    final y0 = math.max(0, (center.dy - r).floor()), y1 = math.min(height - 1, (center.dy + r).ceil());
    final inner = r * hardness;
    for (var y = y0; y <= y1; y++) {
      final row = y * width;
      final dy = y + 0.5 - center.dy;
      for (var x = x0; x <= x1; x++) {
        final dx = x + 0.5 - center.dx;
        final d = math.sqrt(dx * dx + dy * dy);
        if (d > r) continue;
        final strength = d <= inner ? 1.0 : 1.0 - (d - inner) / (r - inner);
        final i = row + x;
        final current = alpha[i];
        alpha[i] = restore
            ? math.max(current, (255 * strength).round())
            : math.min(current, (255 * (1 - strength)).round());
      }
    }
  }

  /// Apply dabs along a stroke so fast finger movement leaves no gaps.
  void stroke(List<Offset> points, double radius, {required bool restore}) {
    if (points.isEmpty) return;
    dab(points.first, radius, restore: restore);
    final step = math.max(1.0, radius * 0.35);
    for (var i = 1; i < points.length; i++) {
      final a = points[i - 1], b = points[i];
      final dist = (b - a).distance;
      final n = (dist / step).ceil();
      for (var k = 1; k <= n; k++) {
        dab(Offset.lerp(a, b, k / n)!, radius, restore: restore);
      }
    }
  }

  /// Smallest rectangle containing the product (alpha above a small threshold), or null.
  Rect? bounds({int threshold = 8}) {
    var minX = width, minY = height, maxX = -1, maxY = -1;
    for (var y = 0; y < height; y++) {
      final row = y * width;
      for (var x = 0; x < width; x++) {
        if (alpha[row + x] > threshold) {
          if (x < minX) minX = x;
          if (x > maxX) maxX = x;
          if (y < minY) minY = y;
          if (y > maxY) maxY = y;
        }
      }
    }
    if (maxX < 0) return null;
    return Rect.fromLTRB(minX.toDouble(), minY.toDouble(), maxX + 1.0, maxY + 1.0);
  }

  /// Photo RGBA + this mask -> RGBA cut-out cropped to [crop] (in pixels).
  /// The product's colour pixels are copied unchanged; only alpha comes from the mask.
  Uint8List applyTo(Uint8List photoRgba, Rect crop) {
    final cx = crop.left.toInt(), cy = crop.top.toInt();
    final cw = crop.width.toInt(), ch = crop.height.toInt();
    final out = Uint8List(cw * ch * 4);
    for (var y = 0; y < ch; y++) {
      final src = ((cy + y) * width + cx) * 4;
      final dst = y * cw * 4;
      out.setRange(dst, dst + cw * 4, photoRgba, src);
      for (var x = 0; x < cw; x++) {
        out[dst + x * 4 + 3] = alpha[(cy + y) * width + cx + x];
      }
    }
    return out;
  }
}

/// Undo history for brush edits (bounded, masks are ~2 MB each at 1600x1200).
class MaskHistory {
  MaskHistory({this.limit = 8});

  final int limit;
  final List<CutoutMask> _stack = [];

  bool get canUndo => _stack.isNotEmpty;

  void push(CutoutMask m) {
    _stack.add(m.copy());
    if (_stack.length > limit) _stack.removeAt(0);
  }

  CutoutMask? pop() => _stack.isEmpty ? null : _stack.removeLast();
}
