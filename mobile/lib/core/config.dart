/// Build-time configuration. Pass with --dart-define, e.g.
///   flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000
library;

const apiBaseUrl = String.fromEnvironment('API_BASE_URL', defaultValue: 'http://10.0.2.2:8000');

/// Shown on exports for the free plan.
const appName = 'AI Photo';

/// Longest side of photos we process. Big enough for 1080-2000 px exports, small enough for cheap
/// phones' memory and slow uploads.
const maxPhotoSide = 1600;
