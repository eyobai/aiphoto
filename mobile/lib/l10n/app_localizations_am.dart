// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for Amharic (`am`).
class AppLocalizationsAm extends AppLocalizations {
  AppLocalizationsAm([String locale = 'am']) : super(locale);

  @override
  String get appTitle => 'AI Photo';

  @override
  String get homeHeadline => 'የዕቃዎን ፎቶ ያንሱ። ፕሮፌሽናል እናደርገዋለን።';

  @override
  String get takePhoto => 'ፎቶ አንሳ';

  @override
  String get chooseFromGallery => 'ከጋለሪ ምረጥ';

  @override
  String credits(int count) {
    return '$count ክሬዲት';
  }

  @override
  String get language => 'ቋንቋ';

  @override
  String get findingProduct => 'ዕቃውን በመለየት ላይ…';

  @override
  String uploadingPhoto(int percent) {
    return 'ፎቶውን በመላክ ላይ… $percent%';
  }

  @override
  String get cutoutFailed => 'ዕቃውን መለየት አልተቻለም። ኢንተርኔትዎን አረጋግጠው እንደገና ይሞክሩ።';

  @override
  String get retry => 'እንደገና ሞክር';

  @override
  String get touchUpTitle => 'ጠርዙን አስተካክል';

  @override
  String get touchUpHint => 'ዳራውን ለማጥፋት ወይም የጎደለውን ለመመለስ በጣትዎ ይቀቡ።';

  @override
  String get erase => 'አጥፋ';

  @override
  String get restore => 'መልስ';

  @override
  String get brushSize => 'የብሩሽ መጠን';

  @override
  String get undo => 'ቀልብስ';

  @override
  String get next => 'ቀጥል';

  @override
  String get editorTitle => 'ዲዛይን';

  @override
  String get background => 'ዳራ';

  @override
  String get text => 'ጽሑፍ';

  @override
  String get logo => 'ሎጎ';

  @override
  String get delete => 'ሰርዝ';

  @override
  String get export => 'አስቀምጥ';

  @override
  String get colors => 'ቀለሞች';

  @override
  String get gradients => 'ቅልቅል ቀለሞች';

  @override
  String get aiScene => 'AI ዳራ';

  @override
  String generate(int cost) {
    return 'ፍጠር ($cost ክሬዲት)';
  }

  @override
  String get generating => 'ዳራውን በመፍጠር ላይ… ከ10–20 ሰከንድ ይወስዳል';

  @override
  String get describeScene => 'የሚፈልጉትን ዳራ ይግለጹ (ለምሳሌ፦ የእንጨት ጠረጴዛ)';

  @override
  String get notEnoughCredits => 'በቂ ክሬዲት የለዎትም።';

  @override
  String get offline => 'ኢንተርኔት የለም። ሲገናኙ እንደገና ይሞክሩ።';

  @override
  String get contentRejected => 'ይህን ዳራ መፍጠር አልተቻለም። ሌላ መግለጫ ይሞክሩ።';

  @override
  String get rateLimited => 'በጣም ብዙ ጥያቄ። ጥቂት ደቂቃ ቆይተው ይሞክሩ።';

  @override
  String get genericError => 'ችግር ተፈጥሯል። እባክዎ እንደገና ይሞክሩ።';

  @override
  String get creditsRefunded => 'ክሬዲትዎ ተመልሷል።';

  @override
  String get addText => 'ጽሑፍ ጨምር';

  @override
  String get typeHere => 'እዚህ ይጻፉ';

  @override
  String get sampleText => 'አዲስ ዕቃ ገብቷል';

  @override
  String get font => 'ፊደል';

  @override
  String get bold => 'ደማቅ';

  @override
  String get size => 'መጠን';

  @override
  String get color => 'ቀለም';

  @override
  String get textBackground => 'ምልክት';

  @override
  String get exportTitle => 'ፎቶዎቹን አስቀምጥ';

  @override
  String get exportFormats => 'መጠኖች';

  @override
  String get presetSquare => 'ኢንስታግራም / ፌስቡክ 1:1';

  @override
  String get presetPortrait => 'ኢንስታግራም / ፌስቡክ 4:5';

  @override
  String get presetStory => 'ቲክቶክ / ስቶሪ 9:16';

  @override
  String get presetTelegram => 'የቴሌግራም ፖስት';

  @override
  String get presetMarketplace => 'ነጭ ዳራ (ለገበያ)';

  @override
  String get saveToGallery => 'ወደ ጋለሪ አስቀምጥ';

  @override
  String get share => 'አጋራ';

  @override
  String saved(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ፎቶዎች ተቀምጠዋል',
      one: '1 ፎቶ ተቀምጧል',
    );
    return '$_temp0';
  }

  @override
  String get savePermissionDenied => 'ወደ ጋለሪ ለማስቀመጥ የፎቶ ፈቃድ ይስጡ።';

  @override
  String get freePlanWatermark => 'ነጻ ዕቅድ፦ ፎቶዎቹ ጥግ ላይ ትንሽ ምልክት ይኖራቸዋል።';

  @override
  String get cancel => 'ይቅር';

  @override
  String get ok => 'እሺ';

  @override
  String get startOver => 'እንደገና ጀምር';

  @override
  String get shadow => 'ጥላ';

  @override
  String get layerHint => 'ለመምረጥ ይንኩ። ለማንቀሳቀስ ይጎትቱ፣ ለማሳደግ ይቆንጥጡ፣ ለማዞር ያሽከርክሩ።';
}
