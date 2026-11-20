import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    // Scripts, and the app's pure modules: those import nothing from React Native.
    include: ['scripts/**/*.test.mts', 'src/**/*.test.ts'],
  },
});
