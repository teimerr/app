// Sentry's config adds the debug IDs that tie source maps to each bundle
// (decision 0016); NativeWind compiles src/global.css into the app's styles.
const { getSentryExpoConfig } = require('@sentry/react-native/metro');
const { withNativeWind } = require('nativewind/metro');

module.exports = withNativeWind(getSentryExpoConfig(__dirname), {
  input: './src/global.css',
  // React Native Reusables sizes in rem; one rem is 16 points, as on the web.
  inlineRem: 16,
});
