// ESLint for the whole repo: `pnpm lint` runs it once from the root.
// apps/app/eslint.config.js re-exports this file for `expo lint`, so globs here
// start with **/ to match from either directory.
const path = require('node:path');
const { includeIgnoreFile } = require('@eslint/compat');
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const playwright = require('eslint-plugin-playwright');
const globals = require('globals');

// eslint-config-expo scopes its TypeScript setup to .ts/.tsx, and ESLint skips
// files that no block matches without a word. Cover .mts/.cts too;
// scripts/check-lint-coverage.mjs fails if any tracked file is still skipped.
const expoForAllTypeScript = expoConfig.map((block) =>
  block.files?.includes('**/*.ts')
    ? { ...block, files: [...block.files, '**/*.mts', '**/*.cts'] }
    : block,
);

// Project rules. Each one is a mistake that must not come back, with the fix
// in its message. Add to these when you fix a bug (CLAUDE.md, "Fixing mistakes").
const projectSyntaxRules = [
  {
    selector: 'Literal[value=/teimerr\\.app/], TemplateElement[value.raw=/teimerr\\.app/]',
    message:
      "Use DEFAULT_SERVER_URL from @teimerr/core or the user's server. The app must work against any self-hosted server.",
  },
];
// Colors and fonts come from @teimerr/core's theme, which the server's error
// page shares (decision 0022), so nothing in shipped code sets its own.
const themeSyntaxRules = [
  {
    selector:
      'Literal[value=/^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/], Literal[value=/^(rgb|rgba|hsl|hsla)\\(/]',
    message:
      "Take colors from @teimerr/core's theme (useColors() in the app). The server's error page uses the same values; a color set here would drift from it.",
  },
  {
    selector:
      'Property[key.name=/^(color|backgroundColor|borderColor|tintColor|fontFamily)$/][value.type="Literal"]',
    message:
      "Take colors and the font from @teimerr/core's theme (useColors(), fontStyle in the app). The server's error page uses the same values.",
  },
];
const e2eSyntaxRules = [
  {
    selector:
      "CallExpression[callee.property.name='goto'][arguments.0.type!='Literal'][arguments.0.type!='TemplateLiteral']",
    message:
      "Pass page.goto() a literal path such as '/tasks', so `pnpm e2e:coverage` can tell which screens are tested.",
  },
];
const phoneGlobals = [
  {
    name: 'URL',
    message:
      "React Native's URL only approximates the standard: it doesn't validate, lowercase hosts or drop default ports, so shared code behaves differently on phones. Parse explicitly, as normalizeServerUrl in @teimerr/core does.",
  },
];

module.exports = defineConfig([
  includeIgnoreFile(path.join(__dirname, '.gitignore')),
  { ignores: ['**/packages/api-client/src/schema.ts'] },
  expoForAllTypeScript,
  {
    linterOptions: { reportUnusedDisableDirectives: 'error' },
    rules: {
      'no-restricted-syntax': ['error', ...projectSyntaxRules],
    },
  },
  {
    // Config files and scripts run in Node, not in the app.
    files: ['**/*.config.{js,mjs,cjs,ts,mts}', '**/scripts/**'],
    languageOptions: { globals: globals.node },
  },
  {
    // Code that ships to the phone apps.
    files: ['**/src/**/*.ts', '**/src/**/*.tsx'],
    ignores: ['**/*.test.ts', '**/*.test.tsx'],
    rules: {
      'no-restricted-globals': ['error', ...phoneGlobals],
      'no-restricted-syntax': ['error', ...projectSyntaxRules, ...themeSyntaxRules],
    },
  },
  {
    files: ['**/e2e/**/*.ts'],
    ...playwright.configs['flat/recommended'],
    rules: {
      ...playwright.configs['flat/recommended'].rules,
      'no-restricted-syntax': ['error', ...projectSyntaxRules, ...e2eSyntaxRules],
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
