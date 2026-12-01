import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart' show Color;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../../editor/document.dart';
import '../cutout/mask.dart';
import '../cutout/photo.dart';

const _uuid = Uuid();

/// Default product placement, same rule as the backend's floor placement: fit the product inside
/// a box of (0.72 x 0.62) of the canvas and stand it on a line at 86% of the height.
ProductLayer defaultProductLayer(ImageRef image, double productAspect, double canvasAspect) {
  final width = math.min(0.72, 0.62 * productAspect / canvasAspect);
  final heightFraction = width * canvasAspect / productAspect;
  return ProductLayer(
    id: 'product',
    x: 0.5,
    y: 0.86 - heightFraction / 2,
    image: image,
    width: width,
  );
}

class EditorSession {
  const EditorSession({
    required this.document,
    this.images = const {},
    this.selectedId,
    this.photo,
    this.mask,
    this.segmenter,
  });

  final EditorDocument document;

  /// Decoded images by [ImageRef.key].
  final Map<String, ui.Image> images;
  final String? selectedId;
  final PreparedPhoto? photo;
  final CutoutMask? mask;
  final String? segmenter;

  Layer? get selected => selectedId == null ? null : document.layers.where((l) => l.id == selectedId).firstOrNull;

  EditorSession copyWith({
    EditorDocument? document,
    Map<String, ui.Image>? images,
    String? selectedId,
    bool clearSelection = false,
    PreparedPhoto? photo,
    CutoutMask? mask,
    String? segmenter,
  }) => EditorSession(
    document: document ?? this.document,
    images: images ?? this.images,
    selectedId: clearSelection ? null : (selectedId ?? this.selectedId),
    photo: photo ?? this.photo,
    mask: mask ?? this.mask,
    segmenter: segmenter ?? this.segmenter,
  );
}

class SessionController extends Notifier<EditorSession> {
  @override
  EditorSession build() => EditorSession(document: EditorDocument(aspect: '4:5', background: BackgroundSpec.white));

  void startCutout(PreparedPhoto photo, CutoutMask mask, String segmenter) {
    _disposeImages();
    state = EditorSession(
      document: EditorDocument(aspect: '4:5', background: BackgroundSpec.white),
      photo: photo,
      mask: mask,
      segmenter: segmenter,
    );
  }

  void setMask(CutoutMask mask) => state = state.copyWith(mask: mask);

  /// Crop the photo to the product, apply the mask, and place it on the canvas.
  Future<bool> commitCutout() async {
    final photo = state.photo, mask = state.mask;
    if (photo == null || mask == null) return false;
    final bounds = mask.bounds();
    if (bounds == null) return false;
    final rgba = mask.applyTo(photo.rgba, bounds);
    final image = await imageFromRgba(rgba, bounds.width.toInt(), bounds.height.toInt());
    final ref = ImageRef(localPath: 'cutout:${_uuid.v4()}');
    final layer = defaultProductLayer(ref, image.width / image.height, state.document.aspectValue);
    final others = state.document.layers.where((l) => l is! ProductLayer).toList();
    final old = state.document.product?.image.key;
    final images = {...state.images, ref.key: image};
    if (old != null) images.remove(old)?.dispose();
    state = state.copyWith(
      document: state.document.copyWith(layers: [layer, ...others]),
      images: images,
      selectedId: layer.id,
    );
    return true;
  }

  void setAspect(String aspect) {
    final doc = state.document;
    final product = doc.product;
    final img = product == null ? null : state.images[product.image.key];
    var layers = doc.layers;
    if (product != null && img != null) {
      // Re-run the default placement for the product so it stays on the floor line.
      final placed = defaultProductLayer(product.image, img.width / img.height, _aspectValue(aspect));
      layers = [for (final l in layers) l is ProductLayer ? placed.copyWith(shadow: l.shadow) : l];
    }
    state = state.copyWith(document: doc.copyWith(aspect: aspect, layers: layers));
  }

  void setBackground(BackgroundSpec bg) {
    final old = state.document.background.image?.key;
    if (old != null && old != bg.image?.key) state.images[old]?.dispose();
    state = state.copyWith(
      document: state.document.copyWith(background: bg),
      images: old == null ? null : ({...state.images}..remove(old)),
    );
  }

  Future<void> setBackgroundImage(Uint8List bytes, ImageRef ref) async {
    final img = await decodeImage(bytes);
    final old = state.document.background.image?.key;
    final images = {...state.images, ref.key: img};
    if (old != null && old != ref.key) images.remove(old)?.dispose();
    state = state.copyWith(
      document: state.document.copyWith(background: BackgroundSpec.image(ref)),
      images: images,
    );
  }

  void select(String? id) => state = id == null ? state.copyWith(clearSelection: true) : state.copyWith(selectedId: id);

  void updateLayer(Layer layer) => state = state.copyWith(document: state.document.replaceLayer(layer));

  void removeSelected() {
    final sel = state.selected;
    if (sel == null) return;
    state = state.copyWith(document: state.document.removeLayer(sel.id), clearSelection: true);
  }

  TextLayer addText(String text, {Color color = const Color(0xFF111111), Color? background}) {
    final layer = TextLayer(
      id: 'text-${_uuid.v4()}',
      x: 0.5,
      y: 0.12,
      text: text,
      color: color,
      background: background,
    );
    state = state.copyWith(document: state.document.copyWith(layers: [...state.document.layers, layer]), selectedId: layer.id);
    return layer;
  }

  Future<void> addLogo(Uint8List bytes) async {
    final img = await decodeImage(bytes);
    final ref = ImageRef(localPath: 'logo:${_uuid.v4()}');
    final layer = LogoLayer(id: 'logo-${_uuid.v4()}', x: 0.84, y: 0.09, image: ref, width: 0.2);
    state = state.copyWith(
      document: state.document.copyWith(layers: [...state.document.layers, layer]),
      images: {...state.images, ref.key: img},
      selectedId: layer.id,
    );
  }

  void _disposeImages() {
    for (final img in state.images.values) {
      img.dispose();
    }
  }

  static double _aspectValue(String aspect) {
    final p = aspect.split(':');
    return double.parse(p[0]) / double.parse(p[1]);
  }
}

final sessionProvider = NotifierProvider<SessionController, EditorSession>(SessionController.new);
