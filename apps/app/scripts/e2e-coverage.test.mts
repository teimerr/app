import { describe, expect, it } from 'vitest';

import { routeForFile, routeMatcher, uncoveredRoutes, visitedPaths } from './e2e-coverage.mts';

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
});

describe('uncoveredRoutes', () => {
  it('lists the routes no visited path reaches', () => {
    expect(uncoveredRoutes(['/', '/tasks/[id]', '/settings'], ['/', '/tasks/x'])).toEqual([
      '/settings',
    ]);
  });
});
