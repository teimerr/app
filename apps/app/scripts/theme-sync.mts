// `pnpm theme:sync`: after changing packages/core/src/theme.json, write the
// app's CSS variables and the server's copy of the theme. Tests fail until
// both match (apps/app/scripts/theme-css.test.mts, the server's test_theme).
import { copyFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { THEME_JSON, themeColors, themeCss } from './theme-css.mts';

const repo = join(import.meta.dirname, '..', '..', '..');

writeFileSync(join(repo, 'apps', 'app', 'src', 'global.css'), themeCss(themeColors()));
copyFileSync(THEME_JSON, join(repo, 'apps', 'server', 'src', 'teimerr', 'web', 'theme.json'));
console.log('Wrote apps/app/src/global.css and the server copy of theme.json.');
