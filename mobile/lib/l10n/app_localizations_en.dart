// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for English (`en`).
class AppLocalizationsEn extends AppLocalizations {
  AppLocalizationsEn([String locale = 'en']) : super(locale);

  @override
  String get appTitle => 'AI Photo';

  @override
  String get homeHeadline =>
      'Take a photo of your product. We make it look professional.';

  @override
  String get takePhoto => 'Take photo';

  @override
  String get chooseFromGallery => 'Choose from gallery';

  @override
  String credits(int count) {
    return '$count credits';
  }

  @override
  String get language => 'Language';

  @override
  String get findingProduct => 'Finding your product…';

  @override
  String uploadingPhoto(int percent) {
    return 'Sending photo… $percent%';
  }

  @override
  String get cutoutFailed =>
      'Couldn\'t find the product. Check your internet and try again.';

  @override
  String get retry => 'Try again';

  @override
  String get touchUpTitle => 'Fix the edges';

  @override
  String get touchUpHint =>
      'Paint to erase background or restore missed parts.';

  @override
  String get erase => 'Erase';

  @override
  String get restore => 'Restore';

  @override
  String get brushSize => 'Brush size';

  @override
  String get undo => 'Undo';

  @override
  String get next => 'Next';

  @override
  String get editorTitle => 'Design';

  @override
  String get background => 'Background';

  @override
  String get text => 'Text';

  @override
  String get logo => 'Logo';

  @override
  String get delete => 'Delete';

  @override
  String get export => 'Save';

  @override
  String get colors => 'Colours';

  @override
  String get gradients => 'Gradients';

  @override
  String get aiScene => 'AI scene';

  @override
  String generate(int cost) {
    return 'Create ($cost credit)';
  }

  @override
  String get generating =>
      'Creating your scene… this takes about 10–20 seconds';

  @override
  String get describeScene => 'Describe a background (e.g. a wooden table)';

  @override
  String get notEnoughCredits => 'You don\'t have enough credits.';

  @override
  String get offline => 'No internet. Try again when you\'re connected.';

  @override
  String get contentRejected =>
      'That background couldn\'t be made. Try a different description.';

  @override
  String get rateLimited =>
      'Too many requests. Wait a few minutes and try again.';

  @override
  String get genericError => 'Something went wrong. Please try again.';

  @override
  String get creditsRefunded => 'Your credit was refunded.';

  @override
  String get addText => 'Add text';

  @override
  String get typeHere => 'Type here';

  @override
  String get sampleText => 'New stock';

  @override
  String get font => 'Font';

  @override
  String get bold => 'Bold';

  @override
  String get size => 'Size';

  @override
  String get color => 'Colour';

  @override
  String get textBackground => 'Label';

  @override
  String get exportTitle => 'Save photos';

  @override
  String get exportFormats => 'Sizes';

  @override
  String get presetSquare => 'Instagram / Facebook 1:1';

  @override
  String get presetPortrait => 'Instagram / Facebook 4:5';

  @override
  String get presetStory => 'TikTok / Stories 9:16';

  @override
  String get presetTelegram => 'Telegram post';

  @override
  String get presetMarketplace => 'White background (marketplace)';

  @override
  String get saveToGallery => 'Save to gallery';

  @override
  String get share => 'Share';

  @override
  String saved(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count photos saved',
      one: '1 photo saved',
    );
    return '$_temp0';
  }

  @override
  String get savePermissionDenied =>
      'Allow access to photos to save to the gallery.';

  @override
  String get freePlanWatermark =>
      'Free plan: photos have a small mark in the corner.';

  @override
  String get cancel => 'Cancel';

  @override
  String get ok => 'OK';

  @override
  String get startOver => 'Start over';

  @override
  String get shadow => 'Shadow';

  @override
  String get layerHint =>
      'Tap to select. Drag, pinch and twist to move, resize and rotate.';
}
