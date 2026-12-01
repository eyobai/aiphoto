/// The editor document: a background plus an ordered list of layers.
///
/// This JSON shape is shared with the backend: templates are stored in it and the server renders
/// batch jobs from it. Coordinates are resolution-independent so one document renders at every
/// export size:
///  * `x`, `y`: centre of the layer as fractions of canvas width / height (0..1)
///  * `width` (images) and `size` (text): fractions of the canvas width
///  * `rotation`: radians, clockwise
library;

import 'dart:ui' show Color;

const int documentVersion = 1;

/// Where an image comes from. A local file during editing, an uploaded asset once synced, or a
/// URL for templates and AI scenes. `key` identifies the decoded image in the editor's cache.
class ImageRef {
  const ImageRef({this.assetId, this.url, this.localPath});

  final String? assetId;
  final String? url;
  final String? localPath;

  String get key => assetId ?? localPath ?? url ?? '';

  Map<String, Object?> toJson() => {
    if (assetId != null) 'asset_id': assetId,
    if (url != null) 'url': url,
    if (localPath != null) 'local_path': localPath,
  };

  factory ImageRef.fromJson(Map<String, Object?> j) => ImageRef(
    assetId: j['asset_id'] as String?,
    url: j['url'] as String?,
    localPath: j['local_path'] as String?,
  );

  @override
  bool operator ==(Object other) => other is ImageRef && other.key == key;

  @override
  int get hashCode => key.hashCode;
}

enum BackgroundKind { solid, linear, radial, image }

class BackgroundSpec {
  const BackgroundSpec._(this.kind, this.colors, this.angle, this.image);

  factory BackgroundSpec.solid(Color color) => BackgroundSpec._(BackgroundKind.solid, [color], 0, null);
  factory BackgroundSpec.linear(Color a, Color b, {double angleDeg = 90}) =>
      BackgroundSpec._(BackgroundKind.linear, [a, b], angleDeg, null);
  factory BackgroundSpec.radial(Color inner, Color outer) =>
      BackgroundSpec._(BackgroundKind.radial, [inner, outer], 0, null);
  factory BackgroundSpec.image(ImageRef ref) => BackgroundSpec._(BackgroundKind.image, const [], 0, ref);

  static final white = BackgroundSpec.solid(const Color(0xFFFFFFFF));

  final BackgroundKind kind;
  final List<Color> colors;

  /// Linear gradients: 0 = left to right, 90 = top to bottom (same as the backend).
  final double angle;
  final ImageRef? image;

  Color get primary => colors.isEmpty ? const Color(0xFFFFFFFF) : colors.first;

  Map<String, Object?> toJson() => {
    'type': kind.name,
    if (colors.isNotEmpty) 'colors': colors.map(colorToHex).toList(),
    if (kind == BackgroundKind.linear) 'angle': angle,
    if (image != null) 'image': image!.toJson(),
  };

  factory BackgroundSpec.fromJson(Map<String, Object?> j) {
    final kind = BackgroundKind.values.byName(j['type']! as String);
    final colors = ((j['colors'] as List<Object?>?) ?? const []).map((c) => colorFromHex(c! as String)).toList();
    return BackgroundSpec._(
      kind,
      kind == BackgroundKind.solid && colors.isEmpty ? [const Color(0xFFFFFFFF)] : colors,
      (j['angle'] as num?)?.toDouble() ?? 90,
      j['image'] == null ? null : ImageRef.fromJson((j['image']! as Map).cast<String, Object?>()),
    );
  }
}

enum ShadowMode { none, contact, soft }

enum TextAlignment { left, center, right }

sealed class Layer {
  const Layer({required this.id, required this.x, required this.y, this.rotation = 0});

  final String id;
  final double x;
  final double y;
  final double rotation;

  String get type;

  Layer moved({double? x, double? y, double? rotation});

  /// Scale the layer's size by [factor] (pinch).
  Layer scaled(double factor);

  Map<String, Object?> toJson();

  Map<String, Object?> baseJson() => {'id': id, 'type': type, 'x': x, 'y': y, 'rotation': rotation};

  static Layer fromJson(Map<String, Object?> j) => switch (j['type']) {
    'product' => ProductLayer.fromJson(j),
    'text' => TextLayer.fromJson(j),
    'logo' => LogoLayer.fromJson(j),
    final t => throw FormatException('unknown layer type $t'),
  };
}

class ProductLayer extends Layer {
  const ProductLayer({
    required super.id,
    required super.x,
    required super.y,
    super.rotation,
    required this.image,
    required this.width,
    this.shadow = ShadowMode.contact,
  });

  final ImageRef image;
  final double width;
  final ShadowMode shadow;

  @override
  String get type => 'product';

  @override
  ProductLayer moved({double? x, double? y, double? rotation}) => copyWith(x: x, y: y, rotation: rotation);

  @override
  ProductLayer scaled(double factor) => copyWith(width: (width * factor).clamp(0.05, 2.0));

  ProductLayer copyWith({double? x, double? y, double? rotation, double? width, ShadowMode? shadow, ImageRef? image}) =>
      ProductLayer(
        id: id,
        x: x ?? this.x,
        y: y ?? this.y,
        rotation: rotation ?? this.rotation,
        image: image ?? this.image,
        width: width ?? this.width,
        shadow: shadow ?? this.shadow,
      );

  @override
  Map<String, Object?> toJson() => {...baseJson(), 'image': image.toJson(), 'width': width, 'shadow': shadow.name};

  factory ProductLayer.fromJson(Map<String, Object?> j) => ProductLayer(
    id: j['id']! as String,
    x: (j['x']! as num).toDouble(),
    y: (j['y']! as num).toDouble(),
    rotation: (j['rotation'] as num?)?.toDouble() ?? 0,
    image: ImageRef.fromJson((j['image']! as Map).cast<String, Object?>()),
    width: (j['width']! as num).toDouble(),
    shadow: ShadowMode.values.byName((j['shadow'] as String?) ?? 'contact'),
  );
}

class TextLayer extends Layer {
  const TextLayer({
    required super.id,
    required super.x,
    required super.y,
    super.rotation,
    required this.text,
    this.font = 'NotoSansEthiopic',
    this.bold = true,
    this.size = 0.07,
    this.color = const Color(0xFF111111),
    this.background,
    this.align = TextAlignment.center,
  });

  final String text;
  final String font;
  final bool bold;
  final double size;
  final Color color;

  /// Optional pill behind the text (price tags, "SALE" badges).
  final Color? background;
  final TextAlignment align;

  @override
  String get type => 'text';

  @override
  TextLayer moved({double? x, double? y, double? rotation}) => copyWith(x: x, y: y, rotation: rotation);

  @override
  TextLayer scaled(double factor) => copyWith(size: (size * factor).clamp(0.015, 0.4));

  TextLayer copyWith({
    double? x,
    double? y,
    double? rotation,
    String? text,
    String? font,
    bool? bold,
    double? size,
    Color? color,
    Color? background,
    bool clearBackground = false,
    TextAlignment? align,
  }) => TextLayer(
    id: id,
    x: x ?? this.x,
    y: y ?? this.y,
    rotation: rotation ?? this.rotation,
    text: text ?? this.text,
    font: font ?? this.font,
    bold: bold ?? this.bold,
    size: size ?? this.size,
    color: color ?? this.color,
    background: clearBackground ? null : (background ?? this.background),
    align: align ?? this.align,
  );

  @override
  Map<String, Object?> toJson() => {
    ...baseJson(),
    'text': text,
    'font': font,
    'bold': bold,
    'size': size,
    'color': colorToHex(color),
    if (background != null) 'background': colorToHex(background!),
    'align': align.name,
  };

  factory TextLayer.fromJson(Map<String, Object?> j) => TextLayer(
    id: j['id']! as String,
    x: (j['x']! as num).toDouble(),
    y: (j['y']! as num).toDouble(),
    rotation: (j['rotation'] as num?)?.toDouble() ?? 0,
    text: j['text']! as String,
    font: (j['font'] as String?) ?? 'NotoSansEthiopic',
    bold: (j['bold'] as bool?) ?? true,
    size: (j['size'] as num?)?.toDouble() ?? 0.07,
    color: colorFromHex((j['color'] as String?) ?? '#111111'),
    background: j['background'] == null ? null : colorFromHex(j['background']! as String),
    align: TextAlignment.values.byName((j['align'] as String?) ?? 'center'),
  );
}

class LogoLayer extends Layer {
  const LogoLayer({
    required super.id,
    required super.x,
    required super.y,
    super.rotation,
    required this.image,
    this.width = 0.18,
  });

  final ImageRef image;
  final double width;

  @override
  String get type => 'logo';

  @override
  LogoLayer moved({double? x, double? y, double? rotation}) => LogoLayer(
    id: id,
    x: x ?? this.x,
    y: y ?? this.y,
    rotation: rotation ?? this.rotation,
    image: image,
    width: width,
  );

  @override
  LogoLayer scaled(double factor) =>
      LogoLayer(id: id, x: x, y: y, rotation: rotation, image: image, width: (width * factor).clamp(0.03, 1.0));

  @override
  Map<String, Object?> toJson() => {...baseJson(), 'image': image.toJson(), 'width': width};

  factory LogoLayer.fromJson(Map<String, Object?> j) => LogoLayer(
    id: j['id']! as String,
    x: (j['x']! as num).toDouble(),
    y: (j['y']! as num).toDouble(),
    rotation: (j['rotation'] as num?)?.toDouble() ?? 0,
    image: ImageRef.fromJson((j['image']! as Map).cast<String, Object?>()),
    width: (j['width'] as num?)?.toDouble() ?? 0.18,
  );
}

class EditorDocument {
  const EditorDocument({required this.aspect, required this.background, this.layers = const []});

  /// Design aspect ratio, e.g. "4:5". Exports to other ratios keep relative positions.
  final String aspect;
  final BackgroundSpec background;

  /// Bottom to top.
  final List<Layer> layers;

  double get aspectValue {
    final parts = aspect.split(':');
    return double.parse(parts[0]) / double.parse(parts[1]);
  }

  ProductLayer? get product => layers.whereType<ProductLayer>().firstOrNull;

  EditorDocument copyWith({String? aspect, BackgroundSpec? background, List<Layer>? layers}) =>
      EditorDocument(
        aspect: aspect ?? this.aspect,
        background: background ?? this.background,
        layers: layers ?? this.layers,
      );

  EditorDocument replaceLayer(Layer layer) =>
      copyWith(layers: [for (final l in layers) l.id == layer.id ? layer : l]);

  EditorDocument removeLayer(String id) => copyWith(layers: layers.where((l) => l.id != id).toList());

  EditorDocument bringToFront(String id) {
    final layer = layers.firstWhere((l) => l.id == id);
    return copyWith(layers: [...layers.where((l) => l.id != id), layer]);
  }

  Map<String, Object?> toJson() => {
    'version': documentVersion,
    'aspect': aspect,
    'background': background.toJson(),
    'layers': layers.map((l) => l.toJson()).toList(),
  };

  factory EditorDocument.fromJson(Map<String, Object?> j) {
    final version = (j['version'] as num?)?.toInt() ?? 1;
    if (version > documentVersion) {
      throw FormatException('document version $version is newer than this app ($documentVersion)');
    }
    return EditorDocument(
      aspect: (j['aspect'] as String?) ?? '1:1',
      background: BackgroundSpec.fromJson((j['background']! as Map).cast<String, Object?>()),
      layers: ((j['layers'] as List<Object?>?) ?? const [])
          .map((l) => Layer.fromJson((l! as Map).cast<String, Object?>()))
          .toList(),
    );
  }
}

String colorToHex(Color c) {
  String two(double v) => (v * 255).round().clamp(0, 255).toRadixString(16).padLeft(2, '0');
  final rgb = '${two(c.r)}${two(c.g)}${two(c.b)}'.toUpperCase();
  return c.a >= 1.0 ? '#$rgb' : '#${two(c.a).toUpperCase()}$rgb';
}

Color colorFromHex(String hex) {
  var h = hex.replaceFirst('#', '');
  if (h.length == 3) h = h.split('').map((c) => '$c$c').join();
  if (h.length == 6) h = 'FF$h';
  if (h.length != 8) throw FormatException('bad colour $hex');
  return Color(int.parse(h, radix: 16));
}
