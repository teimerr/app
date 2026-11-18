// Fails when a screen under src/app has no Playwright spec that visits it.
// Run with `pnpm e2e:coverage`; CI runs it in the e2e job.
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { routeForFile, uncoveredRoutes, visitedPaths } from './e2e-coverage.mts';

const appRoot = join(import.meta.dirname, '..');
const routesDir = join(appRoot, 'src', 'app');
const specsDir = join(appRoot, 'e2e');

function filesUnder(dir: string): string[] {
  return readdirSync(dir, { recursive: true, encoding: 'utf8' }).map((file) =>
    file.split('\\').join('/'),
  );
}

const routes = [
  ...new Set(filesUnder(routesDir).flatMap((file) => routeForFile(file) ?? [])),
].sort();
const visited = filesUnder(specsDir)
  .filter((file) => file.endsWith('.ts'))
  .flatMap((file) => visitedPaths(readFileSync(join(specsDir, file), 'utf8')));
const missing = uncoveredRoutes(routes, visited);

if (missing.length > 0) {
  console.error(`These screens have no e2e test that visits them:\n`);
  for (const route of missing) console.error(`  ${route}`);
  console.error(
    `\nAdd a spec under apps/app/e2e/ that calls page.goto() with a path to each screen.`,
  );
  process.exit(1);
}
console.log(`E2E coverage: all ${routes.length} screens are visited by a spec.`);
