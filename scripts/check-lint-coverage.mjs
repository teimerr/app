// Fails when ESLint skips a tracked JavaScript or TypeScript file, for example
// because no config block matches its extension. ESLint skips such files
// without a word, and every project rule would silently miss them.
import { execFileSync } from 'node:child_process';

import { ESLint } from 'eslint';

const SOURCE_FILES = ['*.js', '*.jsx', '*.mjs', '*.cjs', '*.ts', '*.tsx', '*.mts', '*.cts'];
const GENERATED = new Set(['packages/api-client/src/schema.ts']);

const tracked = execFileSync('git', ['ls-files', '--', ...SOURCE_FILES], { encoding: 'utf8' })
  .split('\n')
  .filter((file) => file !== '' && !GENERATED.has(file));

const eslint = new ESLint();
const skipped = [];
for (const file of tracked) {
  if (await eslint.isPathIgnored(file)) skipped.push(file);
}

if (skipped.length > 0) {
  console.error('ESLint skips these tracked files:\n');
  for (const file of skipped) console.error(`  ${file}`);
  console.error('\nMake a block in eslint.config.js match them, or list generated files in GENERATED.');
  process.exit(1);
}
console.log(`ESLint covers all ${tracked.length} tracked source files.`);
