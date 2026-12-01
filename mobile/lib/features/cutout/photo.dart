import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter_image_compress/flutter_image_compress.dart';
import 'package:path_provider/path_provider.dart';
import 'package:uuid/uuid.dart';

import '../../core/config.dart';

/// A photo ready for cut-out: upright (EXIF rotation applied), at most [maxPhotoSide] px, as a
/// JPEG file (for ML Kit and upload) and decoded RGBA pixels (for the mask and export).
class PreparedPhoto {
  PreparedPhoto({required this.file, required this.jpeg, required this.width, required this.height, required this.rgba});

  final File file;
  final Uint8List jpeg;
  final int width;
  final int height;
  final Uint8List rgba;
}

Future<PreparedPhoto> preparePhoto(String sourcePath) async {
  // Read only the header for the size (no full decode of a 12 MP photo on a cheap phone).
  final buffer = await ui.ImmutableBuffer.fromFilePath(sourcePath);
  final descriptor = await ui.ImageDescriptor.encoded(buffer);
  final shortSide = descriptor.width < descriptor.height ? descriptor.width : descriptor.height;
  final longSide = descriptor.width > descriptor.height ? descriptor.width : descriptor.height;
  descriptor.dispose();
  buffer.dispose();

  // flutter_image_compress scales so that both sides are >= the minimums. Asking for the target
  // *short* side on both axes gives the right size whatever the EXIF rotation is.
  final scale = longSide > maxPhotoSide ? maxPhotoSide / longSide : 1.0;
  final targetShort = (shortSide * scale).round();

  // Re-encode upright and small: this is what we upload (~200-400 KB instead of 3-6 MB).
  final jpeg = await FlutterImageCompress.compressWithFile(
    sourcePath,
    minWidth: targetShort,
    minHeight: targetShort,
    quality: 88,
    autoCorrectionAngle: true,
    keepExif: false,
    format: CompressFormat.jpeg,
  );
  if (jpeg == null) throw const FormatException('could not read the photo');

  final dir = await getTemporaryDirectory();
  final file = File('${dir.path}/photo_${const Uuid().v4()}.jpg');
  await file.writeAsBytes(jpeg, flush: true);

  final img = await _decode(jpeg);
  final data = await img.toByteData(format: ui.ImageByteFormat.rawRgba);
  final result = PreparedPhoto(
    file: file,
    jpeg: jpeg,
    width: img.width,
    height: img.height,
    rgba: data!.buffer.asUint8List(),
  );
  img.dispose();
  return result;
}

Future<ui.Image> _decode(Uint8List bytes) async {
  final codec = await ui.instantiateImageCodec(bytes);
  return (await codec.getNextFrame()).image;
}

Future<ui.Image> imageFromRgba(Uint8List rgba, int width, int height) async {
  final buffer = await ui.ImmutableBuffer.fromUint8List(rgba);
  final descriptor = ui.ImageDescriptor.raw(buffer, width: width, height: height, pixelFormat: ui.PixelFormat.rgba8888);
  final codec = await descriptor.instantiateCodec();
  return (await codec.getNextFrame()).image;
}

Future<ui.Image> decodeImage(Uint8List bytes) => _decode(bytes);
