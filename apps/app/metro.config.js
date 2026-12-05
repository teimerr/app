// Sentry's config adds the debug IDs that tie source maps to each bundle
// (decision 0016); NativeWind compiles src/global.css into the app's styles.
const { getSentryExpoConfig } = require('@sentry/react-native/metro');
const { withNativeWind } = require('nativewind/metro');
const { proxyDevApi } = require('./scripts/dev-proxy.cjs');

const config = withNativeWind(getSentryExpoConfig(__dirname), {
  input: './src/global.css',
  // React Native Reusables sizes in rem; one rem is 16 points, as on the web.
  inlineRem: 16,
});

const apiPort = Number(process.env['TEIMERR_DEV_API_PORT']);
if (Number.isInteger(apiPort) && apiPort > 0 && apiPort <= 65535) {
  const enhanceMiddleware = config.server.enhanceMiddleware;
  config.server.enhanceMiddleware = (middleware, server) =>
    proxyDevApi(apiPort, enhanceMiddleware?.(middleware, server) ?? middleware);
}

module.exports = config;
