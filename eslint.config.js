// ESLint for every TypeScript package. apps/app/eslint.config.js re-exports this
// file so `expo lint` uses it too, so globs here start with **/ to work from both.
const { defineConfig, globalIgnores } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const playwright = require('eslint-plugin-playwright');

// Project rules. Each one is a mistake that must not come back, with the fix in
// its message. Add to these when you fix a bug (see CLAUDE.md, "Fixing mistakes").
const noTeimerrHostname = {
  selector: 'Literal[value=/teimerr\\.app/], TemplateElement[value.raw=/teimerr\\.app/]',
  message:
    "Use DEFAULT_SERVER_URL from @teimerr/core or the user's server. The app must work against any self-hosted server.",
};
const noUrlGlobal = {
  name: 'URL',
  message:
    "React Native's URL only approximates the standard: it doesn't validate, lowercase hosts or drop default ports, so shared code behaves differently on phones. Parse explicitly, as normalizeServerUrl in @teimerr/core does.",
};
const gotoTakesLiteralPath = {
  selector:
    "CallExpression[callee.property.name='goto'][arguments.0.type!='Literal'][arguments.0.type!='TemplateLiteral']",
  message:
    "Pass page.goto() a literal path such as '/tasks', so `pnpm e2e:coverage` can tell which screens are tested.",
};

module.exports = defineConfig([
  globalIgnores([
    '**/dist/**',
    '**/.expo/**',
    '**/playwright-report/**',
    '**/test-results/**',
    '**/packages/api-client/src/schema.ts',
  ]),
  expoConfig,
  {
    rules: {
      'no-restricted-syntax': ['error', noTeimerrHostname],
    },
  },
  {
    files: ['**/src/**/*.ts', '**/src/**/*.tsx'],
    ignores: ['**/*.test.ts', '**/*.test.tsx'],
    rules: {
      'no-restricted-globals': ['error', noUrlGlobal],
    },
  },
  {
    files: ['**/packages/core/src/server-url.ts', '**/*.test.ts', '**/*.test.mts'],
    rules: {
      'no-restricted-syntax': 'off',
    },
  },
  {
    files: ['**/e2e/**/*.ts'],
    ...playwright.configs['flat/recommended'],
    rules: {
      ...playwright.configs['flat/recommended'].rules,
      'no-restricted-syntax': ['error', noTeimerrHostname, gotoTakesLiteralPath],
      'no-restricted-imports': [
        'error',
        {
          name: '@playwright/test',
          importNames: ['test'],
          message: 'Import test from ./fixtures; it fails a test on browser console errors.',
        },
      ],
    },
  },
  {
    files: ['**/e2e/fixtures.ts'],
    rules: {
      'no-restricted-imports': 'off',
    },
  },
]);
