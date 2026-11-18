const ROUTE_EXTENSION = /\.(tsx|ts|jsx|js)$/;
const PLATFORM_SUFFIX = /\.(web|ios|android|native)$/;
const GOTO_CALL = /\.goto\(\s*(['"`])(.*?)\1/g;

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
  const parts = route
    .split('/')
    .filter(Boolean)
    .map((segment) => {
      if (/^\[\.\.\..+\]$/.test(segment)) return '.+';
      if (/^\[.+\]$/.test(segment)) return '[^/]+';
      return segment.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    });
  return new RegExp(`^/${parts.join('/')}$`);
}

/** Paths passed to page.goto() in a spec; template placeholders become one segment. */
export function visitedPaths(specSource: string): string[] {
  return [...specSource.matchAll(GOTO_CALL)].map((match) => {
    const raw = (match[2] ?? '').replace(/\$\{[^}]*\}/g, 'x');
    const path = raw.split(/[?#]/)[0] ?? '';
    return path.length > 1 ? path.replace(/\/+$/, '') : path;
  });
}

/** Routes that no visited path reaches. */
export function uncoveredRoutes(routes: string[], visited: string[]): string[] {
  return routes.filter((route) => {
    const matcher = routeMatcher(route);
    return !visited.some((path) => matcher.test(path));
  });
}
