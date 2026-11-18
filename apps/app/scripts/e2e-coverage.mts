import ts from 'typescript';

/** Spec files, for both Playwright (testMatch) and the coverage check. */
export const SPEC_FILE = /\.spec\.ts$/;

const ROUTE_EXTENSION = /\.(tsx|ts|jsx|js)$/;
const PLATFORM_SUFFIX = /\.(web|ios|android|native)$/;
const DYNAMIC_SEGMENT = /^\[.+\]$/;
const CATCH_ALL_SEGMENT = /^\[\.\.\..+\]$/;

/**
 * The URL path a file under src/app serves on the web, in Expo Router's
 * notation ("/tasks/[id]"), or null when the file is not a web screen:
 * layouts (_layout), special files (+not-found, +html), API routes (+api)
 * and native-only variants.
 */
export function routeForFile(file: string): string | null {
  if (!ROUTE_EXTENSION.test(file)) return null;
  const stem = file.replace(ROUTE_EXTENSION, '');
  const platform = PLATFORM_SUFFIX.exec(stem)?.[1];
  if (platform !== undefined && platform !== 'web') return null;

  const segments = stem.replace(PLATFORM_SUFFIX, '').split('/');
  const name = segments.at(-1) ?? '';
  if (name.startsWith('_') || name.startsWith('+') || name.endsWith('+api')) return null;
  if (name === 'index') segments.pop();

  const urlSegments = segments.filter((segment) => !/^\(.*\)$/.test(segment));
  return `/${urlSegments.join('/')}`;
}

/** A regex matching every concrete path the route serves. */
export function routeMatcher(route: string): RegExp {
  const parts = routeSegments(route).map((segment) => {
    if (CATCH_ALL_SEGMENT.test(segment)) return '.+';
    if (DYNAMIC_SEGMENT.test(segment)) return '[^/]+';
    return segment.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  });
  return new RegExp(`^/${parts.join('/')}$`);
}

/**
 * The route Expo Router renders for a path: of the routes that match, the most
 * specific one, comparing segments left to right (static, then dynamic, then
 * catch-all). So "/tasks/new" is served by tasks/new.tsx, not tasks/[id].tsx.
 */
export function routeServingPath(routes: readonly string[], path: string): string | undefined {
  return routes
    .filter((route) => routeMatcher(route).test(path))
    .sort((a, b) => compareSpecificity(specificity(b), specificity(a)))[0];
}

/**
 * Paths passed to `.goto()` in a spec, read from its syntax tree, so comments
 * don't count. Template placeholders become one segment ("/tasks/${id}" -> "/tasks/x").
 */
export function visitedPaths(specSource: string): string[] {
  const file = ts.createSourceFile('spec.ts', specSource, ts.ScriptTarget.Latest, false, ts.ScriptKind.TS);
  const paths: string[] = [];
  const visit = (node: ts.Node): void => {
    if (
      ts.isCallExpression(node) &&
      ts.isPropertyAccessExpression(node.expression) &&
      node.expression.name.text === 'goto'
    ) {
      const path = literalText(node.arguments[0]);
      if (path !== null) paths.push(normalizePath(path));
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return paths;
}

/** Routes that no visited path renders. */
export function uncoveredRoutes(routes: readonly string[], visited: readonly string[]): string[] {
  const covered = new Set(visited.map((path) => routeServingPath(routes, path)));
  return routes.filter((route) => !covered.has(route));
}

function routeSegments(route: string): string[] {
  return route.split('/').filter(Boolean);
}

function specificity(route: string): number[] {
  return routeSegments(route).map((segment) => {
    if (CATCH_ALL_SEGMENT.test(segment)) return 0;
    if (DYNAMIC_SEGMENT.test(segment)) return 1;
    return 2;
  });
}

function compareSpecificity(a: number[], b: number[]): number {
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const difference = (a[i] ?? -1) - (b[i] ?? -1);
    if (difference !== 0) return difference;
  }
  return 0;
}

function literalText(node: ts.Expression | undefined): string | null {
  if (node === undefined) return null;
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;
  if (ts.isTemplateExpression(node)) {
    return node.head.text + node.templateSpans.map((span) => `x${span.literal.text}`).join('');
  }
  return null;
}

function normalizePath(raw: string): string {
  const path = raw.split(/[?#]/)[0] ?? '';
  return path.length > 1 ? path.replace(/\/+$/, '') : path;
}
