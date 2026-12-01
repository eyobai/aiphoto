import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:flutter_image_compress/flutter_image_compress.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:gal/gal.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';

import '../../app.dart';
import '../../core/config.dart';
import '../../core/providers.dart';
import '../../editor/document.dart';
import '../../editor/export_presets.dart';
import '../../editor/renderer.dart';
import '../../l10n/app_localizations.dart';
import '../editor/session.dart';

/// Renders one export: document -> PNG (engine) -> JPEG (smaller, what social apps expect).
Future<Uint8List> renderExport(
  EditorDocument doc,
  Map<String, ui.Image> images,
  ExportPreset preset, {
  Watermark? watermark,
}) async {
  final adapted = documentForPreset(doc, preset, images);
  final image = await renderDocument(adapted, images, preset.width, preset.height, watermark: watermark);
  final png = await encodePng(image);
  image.dispose();
  return FlutterImageCompress.compressWithList(png, quality: 90, format: CompressFormat.jpeg, keepExif: false);
}

String presetLabel(AppLocalizations l, ExportPreset p) => switch (p) {
  ExportPreset.instagramSquare => l.presetSquare,
  ExportPreset.instagramPortrait => l.presetPortrait,
  ExportPreset.story => l.presetStory,
  ExportPreset.telegram => l.presetTelegram,
  ExportPreset.marketplaceWhite => l.presetMarketplace,
};

class ExportScreen extends ConsumerStatefulWidget {
  const ExportScreen({super.key});

  @override
  ConsumerState<ExportScreen> createState() => _ExportScreenState();
}

class _ExportScreenState extends ConsumerState<ExportScreen> {
  final Set<ExportPreset> _chosen = {ExportPreset.instagramPortrait, ExportPreset.story, ExportPreset.telegram};
  bool _working = false;
  double _progress = 0;
  List<File> _files = [];

  Future<List<File>> _render() async {
    final session = ref.read(sessionProvider);
    final me = ref.read(meProvider).value;
    final watermark = (me?.hasPro ?? false) ? null : const Watermark(appName);
    final dir = await getTemporaryDirectory();
    final stamp = DateTime.now().millisecondsSinceEpoch;
    final files = <File>[];
    final presets = ExportPreset.values.where(_chosen.contains).toList();
    for (final (i, p) in presets.indexed) {
      final jpeg = await renderExport(session.document, session.images, p, watermark: watermark);
      final f = File('${dir.path}/aiphoto_${stamp}_${p.slug}.jpg');
      await f.writeAsBytes(jpeg, flush: true);
      files.add(f);
      if (mounted) setState(() => _progress = (i + 1) / presets.length);
    }
    return files;
  }

  Future<void> _run({required bool share}) async {
    final l = AppLocalizations.of(context);
    setState(() {
      _working = true;
      _progress = 0;
    });
    try {
      _files = await _render();
      if (share) {
        await SharePlus.instance.share(ShareParams(files: [for (final f in _files) XFile(f.path, mimeType: 'image/jpeg')]));
      } else {
        for (final f in _files) {
          await Gal.putImageBytes(await f.readAsBytes(), album: appName, name: f.uri.pathSegments.last);
        }
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l.saved(_files.length))));
        }
      }
    } on GalException catch (e) {
      if (mounted) {
        final denied = e.type == GalExceptionType.permissionDenied;
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(denied ? l.savePermissionDenied : l.genericError)));
      }
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _working = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final me = ref.watch(meProvider).value;
    return Scaffold(
      appBar: AppBar(title: Text(l.exportTitle)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(l.exportFormats, style: Theme.of(context).textTheme.titleMedium),
          for (final p in ExportPreset.values)
            CheckboxListTile(
              value: _chosen.contains(p),
              onChanged: _working ? null : (v) => setState(() => v! ? _chosen.add(p) : _chosen.remove(p)),
              title: Text(presetLabel(l, p)),
              subtitle: Text('${p.width} × ${p.height}'),
              contentPadding: EdgeInsets.zero,
            ),
          if (!(me?.hasPro ?? false))
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text(l.freePlanWatermark, style: Theme.of(context).textTheme.bodySmall),
            ),
          const SizedBox(height: 16),
          if (_working) LinearProgressIndicator(value: _progress == 0 ? null : _progress),
          const SizedBox(height: 16),
          FilledButton.icon(
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
            icon: const Icon(Icons.save_alt),
            label: Text(l.saveToGallery),
            onPressed: _working || _chosen.isEmpty ? null : () => _run(share: false),
          ),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(52)),
            icon: const Icon(Icons.share),
            label: Text(l.share),
            onPressed: _working || _chosen.isEmpty ? null : () => _run(share: true),
          ),
        ],
      ),
    );
  }
}
