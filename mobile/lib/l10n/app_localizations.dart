import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/intl.dart' as intl;

import 'app_localizations_am.dart';
import 'app_localizations_en.dart';

// ignore_for_file: type=lint

/// Callers can lookup localized strings with an instance of AppLocalizations
/// returned by `AppLocalizations.of(context)`.
///
/// Applications need to include `AppLocalizations.delegate()` in their app's
/// `localizationDelegates` list, and the locales they support in the app's
/// `supportedLocales` list. For example:
///
/// ```dart
/// import 'l10n/app_localizations.dart';
///
/// return MaterialApp(
///   localizationsDelegates: AppLocalizations.localizationsDelegates,
///   supportedLocales: AppLocalizations.supportedLocales,
///   home: MyApplicationHome(),
/// );
/// ```
///
/// ## Update pubspec.yaml
///
/// Please make sure to update your pubspec.yaml to include the following
/// packages:
///
/// ```yaml
/// dependencies:
///   # Internationalization support.
///   flutter_localizations:
///     sdk: flutter
///   intl: any # Use the pinned version from flutter_localizations
///
///   # Rest of dependencies
/// ```
///
/// ## iOS Applications
///
/// iOS applications define key application metadata, including supported
/// locales, in an Info.plist file that is built into the application bundle.
/// To configure the locales supported by your app, you’ll need to edit this
/// file.
///
/// First, open your project’s ios/Runner.xcworkspace Xcode workspace file.
/// Then, in the Project Navigator, open the Info.plist file under the Runner
/// project’s Runner folder.
///
/// Next, select the Information Property List item, select Add Item from the
/// Editor menu, then select Localizations from the pop-up menu.
///
/// Select and expand the newly-created Localizations item then, for each
/// locale your application supports, add a new item and select the locale
/// you wish to add from the pop-up menu in the Value field. This list should
/// be consistent with the languages listed in the AppLocalizations.supportedLocales
/// property.
abstract class AppLocalizations {
  AppLocalizations(String locale)
    : localeName = intl.Intl.canonicalizedLocale(locale.toString());

  final String localeName;

  static AppLocalizations of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations)!;
  }

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  /// A list of this localizations delegate along with the default localizations
  /// delegates.
  ///
  /// Returns a list of localizations delegates containing this delegate along with
  /// GlobalMaterialLocalizations.delegate, GlobalCupertinoLocalizations.delegate,
  /// and GlobalWidgetsLocalizations.delegate.
  ///
  /// Additional delegates can be added by appending to this list in
  /// MaterialApp. This list does not have to be used at all if a custom list
  /// of delegates is preferred or required.
  static const List<LocalizationsDelegate<dynamic>> localizationsDelegates =
      <LocalizationsDelegate<dynamic>>[
        delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ];

  /// A list of this localizations delegate's supported locales.
  static const List<Locale> supportedLocales = <Locale>[
    Locale('am'),
    Locale('en'),
  ];

  /// No description provided for @appTitle.
  ///
  /// In en, this message translates to:
  /// **'AI Photo'**
  String get appTitle;

  /// No description provided for @homeHeadline.
  ///
  /// In en, this message translates to:
  /// **'Take a photo of your product. We make it look professional.'**
  String get homeHeadline;

  /// No description provided for @takePhoto.
  ///
  /// In en, this message translates to:
  /// **'Take photo'**
  String get takePhoto;

  /// No description provided for @chooseFromGallery.
  ///
  /// In en, this message translates to:
  /// **'Choose from gallery'**
  String get chooseFromGallery;

  /// No description provided for @credits.
  ///
  /// In en, this message translates to:
  /// **'{count} credits'**
  String credits(int count);

  /// No description provided for @language.
  ///
  /// In en, this message translates to:
  /// **'Language'**
  String get language;

  /// No description provided for @findingProduct.
  ///
  /// In en, this message translates to:
  /// **'Finding your product…'**
  String get findingProduct;

  /// No description provided for @uploadingPhoto.
  ///
  /// In en, this message translates to:
  /// **'Sending photo… {percent}%'**
  String uploadingPhoto(int percent);

  /// No description provided for @cutoutFailed.
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t find the product. Check your internet and try again.'**
  String get cutoutFailed;

  /// No description provided for @retry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get retry;

  /// No description provided for @touchUpTitle.
  ///
  /// In en, this message translates to:
  /// **'Fix the edges'**
  String get touchUpTitle;

  /// No description provided for @touchUpHint.
  ///
  /// In en, this message translates to:
  /// **'Paint to erase background or restore missed parts.'**
  String get touchUpHint;

  /// No description provided for @erase.
  ///
  /// In en, this message translates to:
  /// **'Erase'**
  String get erase;

  /// No description provided for @restore.
  ///
  /// In en, this message translates to:
  /// **'Restore'**
  String get restore;

  /// No description provided for @brushSize.
  ///
  /// In en, this message translates to:
  /// **'Brush size'**
  String get brushSize;

  /// No description provided for @undo.
  ///
  /// In en, this message translates to:
  /// **'Undo'**
  String get undo;

  /// No description provided for @next.
  ///
  /// In en, this message translates to:
  /// **'Next'**
  String get next;

  /// No description provided for @editorTitle.
  ///
  /// In en, this message translates to:
  /// **'Design'**
  String get editorTitle;

  /// No description provided for @background.
  ///
  /// In en, this message translates to:
  /// **'Background'**
  String get background;

  /// No description provided for @text.
  ///
  /// In en, this message translates to:
  /// **'Text'**
  String get text;

  /// No description provided for @logo.
  ///
  /// In en, this message translates to:
  /// **'Logo'**
  String get logo;

  /// No description provided for @delete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get delete;

  /// No description provided for @export.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get export;

  /// No description provided for @colors.
  ///
  /// In en, this message translates to:
  /// **'Colours'**
  String get colors;

  /// No description provided for @gradients.
  ///
  /// In en, this message translates to:
  /// **'Gradients'**
  String get gradients;

  /// No description provided for @aiScene.
  ///
  /// In en, this message translates to:
  /// **'AI scene'**
  String get aiScene;

  /// No description provided for @generate.
  ///
  /// In en, this message translates to:
  /// **'Create ({cost} credit)'**
  String generate(int cost);

  /// No description provided for @generating.
  ///
  /// In en, this message translates to:
  /// **'Creating your scene… this takes about 10–20 seconds'**
  String get generating;

  /// No description provided for @describeScene.
  ///
  /// In en, this message translates to:
  /// **'Describe a background (e.g. a wooden table)'**
  String get describeScene;

  /// No description provided for @notEnoughCredits.
  ///
  /// In en, this message translates to:
  /// **'You don\'t have enough credits.'**
  String get notEnoughCredits;

  /// No description provided for @offline.
  ///
  /// In en, this message translates to:
  /// **'No internet. Try again when you\'re connected.'**
  String get offline;

  /// No description provided for @contentRejected.
  ///
  /// In en, this message translates to:
  /// **'That background couldn\'t be made. Try a different description.'**
  String get contentRejected;

  /// No description provided for @rateLimited.
  ///
  /// In en, this message translates to:
  /// **'Too many requests. Wait a few minutes and try again.'**
  String get rateLimited;

  /// No description provided for @genericError.
  ///
  /// In en, this message translates to:
  /// **'Something went wrong. Please try again.'**
  String get genericError;

  /// No description provided for @creditsRefunded.
  ///
  /// In en, this message translates to:
  /// **'Your credit was refunded.'**
  String get creditsRefunded;

  /// No description provided for @addText.
  ///
  /// In en, this message translates to:
  /// **'Add text'**
  String get addText;

  /// No description provided for @typeHere.
  ///
  /// In en, this message translates to:
  /// **'Type here'**
  String get typeHere;

  /// No description provided for @sampleText.
  ///
  /// In en, this message translates to:
  /// **'New stock'**
  String get sampleText;

  /// No description provided for @font.
  ///
  /// In en, this message translates to:
  /// **'Font'**
  String get font;

  /// No description provided for @bold.
  ///
  /// In en, this message translates to:
  /// **'Bold'**
  String get bold;

  /// No description provided for @size.
  ///
  /// In en, this message translates to:
  /// **'Size'**
  String get size;

  /// No description provided for @color.
  ///
  /// In en, this message translates to:
  /// **'Colour'**
  String get color;

  /// No description provided for @textBackground.
  ///
  /// In en, this message translates to:
  /// **'Label'**
  String get textBackground;

  /// No description provided for @exportTitle.
  ///
  /// In en, this message translates to:
  /// **'Save photos'**
  String get exportTitle;

  /// No description provided for @exportFormats.
  ///
  /// In en, this message translates to:
  /// **'Sizes'**
  String get exportFormats;

  /// No description provided for @presetSquare.
  ///
  /// In en, this message translates to:
  /// **'Instagram / Facebook 1:1'**
  String get presetSquare;

  /// No description provided for @presetPortrait.
  ///
  /// In en, this message translates to:
  /// **'Instagram / Facebook 4:5'**
  String get presetPortrait;

  /// No description provided for @presetStory.
  ///
  /// In en, this message translates to:
  /// **'TikTok / Stories 9:16'**
  String get presetStory;

  /// No description provided for @presetTelegram.
  ///
  /// In en, this message translates to:
  /// **'Telegram post'**
  String get presetTelegram;

  /// No description provided for @presetMarketplace.
  ///
  /// In en, this message translates to:
  /// **'White background (marketplace)'**
  String get presetMarketplace;

  /// No description provided for @saveToGallery.
  ///
  /// In en, this message translates to:
  /// **'Save to gallery'**
  String get saveToGallery;

  /// No description provided for @share.
  ///
  /// In en, this message translates to:
  /// **'Share'**
  String get share;

  /// No description provided for @saved.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 photo saved} other{{count} photos saved}}'**
  String saved(int count);

  /// No description provided for @savePermissionDenied.
  ///
  /// In en, this message translates to:
  /// **'Allow access to photos to save to the gallery.'**
  String get savePermissionDenied;

  /// No description provided for @freePlanWatermark.
  ///
  /// In en, this message translates to:
  /// **'Free plan: photos have a small mark in the corner.'**
  String get freePlanWatermark;

  /// No description provided for @cancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get cancel;

  /// No description provided for @ok.
  ///
  /// In en, this message translates to:
  /// **'OK'**
  String get ok;

  /// No description provided for @startOver.
  ///
  /// In en, this message translates to:
  /// **'Start over'**
  String get startOver;

  /// No description provided for @shadow.
  ///
  /// In en, this message translates to:
  /// **'Shadow'**
  String get shadow;

  /// No description provided for @layerHint.
  ///
  /// In en, this message translates to:
  /// **'Tap to select. Drag, pinch and twist to move, resize and rotate.'**
  String get layerHint;
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(lookupAppLocalizations(locale));
  }

  @override
  bool isSupported(Locale locale) =>
      <String>['am', 'en'].contains(locale.languageCode);

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

AppLocalizations lookupAppLocalizations(Locale locale) {
  // Lookup logic when only language code is specified.
  switch (locale.languageCode) {
    case 'am':
      return AppLocalizationsAm();
    case 'en':
      return AppLocalizationsEn();
  }

  throw FlutterError(
    'AppLocalizations.delegate failed to load unsupported locale "$locale". This is likely '
    'an issue with the localizations generation tool. Please file an issue '
    'on GitHub with a reproducible sample app and the gen-l10n configuration '
    'that was used.',
  );
}
