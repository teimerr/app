import { describe, expect, it } from 'vitest';

import {
  routeForFile,
  routeMatcher,
  routeServingPath,
  SPEC_FILE,
  uncoveredRoutes,
  visitedPaths,
} from './e2e-coverage.mts';

describe('routeForFile', () => {
  it.each([
    ['index.tsx', '/'],
    ['settings.tsx', '/settings'],
    ['tasks/index.tsx', '/tasks'],
    ['tasks/[id].tsx', '/tasks/[id]'],
    ['(tabs)/inbox.tsx', '/inbox'],
    ['(app)/(tabs)/index.tsx', '/'],
    ['files/[...path].tsx', '/files/[...path]'],
    ['about.web.tsx', '/about'],
  ])('%s serves %s', (file, route) => {
    expect(routeForFile(file)).toBe(route);
  });

  it.each([
    '_layout.tsx',
    'tasks/_layout.tsx',
    '+not-found.tsx',
    '+html.tsx',
    'health+api.ts',
    'about.ios.tsx',
    'about.native.tsx',
    'styles.css',
  ])('%s is not a web screen', (file) => {
    expect(routeForFile(file)).toBeNull();
  });
});

describe('routeMatcher', () => {
  it('matches dynamic and catch-all segments', () => {
    expect(routeMatcher('/').test('/')).toBe(true);
    expect(routeMatcher('/tasks/[id]').test('/tasks/abc')).toBe(true);
    expect(routeMatcher('/tasks/[id]').test('/tasks')).toBe(false);
    expect(routeMatcher('/tasks/[id]').test('/tasks/a/b')).toBe(false);
    expect(routeMatcher('/files/[...path]').test('/files/a/b')).toBe(true);
  });
});

describe('routeServingPath', () => {
  const routes = ['/tasks/new', '/tasks/[id]', '/[...missing]'];

  it('prefers static over dynamic over catch-all segments', () => {
    expect(routeServingPath(routes, '/tasks/new')).toBe('/tasks/new');
    expect(routeServingPath(routes, '/tasks/x')).toBe('/tasks/[id]');
    expect(routeServingPath(routes, '/elsewhere')).toBe('/[...missing]');
  });

  it('is undefined when no route matches', () => {
    expect(routeServingPath(['/tasks'], '/settings')).toBeUndefined();
  });
});

describe('visitedPaths', () => {
  it('reads literal and template paths and drops query, hash and trailing slash', () => {
    const spec = `
      await page.goto('/');
      await page.goto("/tasks/?filter=open");
      await page.goto(\`/tasks/\${task.id}#notes\`);
      await page.goto('/settings/');
    `;
    expect(visitedPaths(spec)).toEqual(['/', '/tasks', '/tasks/x', '/settings']);
  });

  it('ignores calls in comments', () => {
    const spec = `
      // await page.goto('/settings');
      /* await page.goto('/inbox'); */
      await page.goto('/');
    `;
    expect(visitedPaths(spec)).toEqual(['/']);
  });
});

describe('uncoveredRoutes', () => {
  it('lists the routes no visited path renders', () => {
    expect(uncoveredRoutes(['/', '/tasks/[id]', '/settings'], ['/', '/tasks/x'])).toEqual([
      '/settings',
    ]);
  });

  it("doesn't count a static sibling as coverage for a dynamic route", () => {
    expect(uncoveredRoutes(['/tasks/new', '/tasks/[id]'], ['/tasks/new'])).toEqual([
      '/tasks/[id]',
    ]);
  });
});

describe('SPEC_FILE', () => {
  it('matches specs, not helpers', () => {
    expect(SPEC_FILE.test('home.spec.ts')).toBe(true);
    expect(SPEC_FILE.test('fixtures.ts')).toBe(false);
  });
});
