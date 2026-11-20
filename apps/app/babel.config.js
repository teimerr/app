// NativeWind compiles className into styles (https://www.nativewind.dev).
module.exports = function config(api) {
  api.cache(true);
  return {
    presets: [['babel-preset-expo', { jsxImportSource: 'nativewind' }], 'nativewind/babel'],
  };
};
