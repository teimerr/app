// Builds apps/app/src/global.css from @teimerr/core's theme.json (decision 0022).
// NativeWind reads the CSS variables, and tailwind.config.js names each one as
// a color (`bg-background`, `text-muted-foreground`, …), so the app's styles
// carry the theme's exact values in light and dark.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import type { ColorScheme, Colors } from '../../../packages/core/src/theme.ts';

export const THEME_JSON = join(import.meta.dirname, '..', '..', '..', 'packages', 'core', 'src', 'theme.json');

/** theme.json's colors. Read as a file, so scripts run in plain Node. */
export function themeColors(): Record<ColorScheme, Colors> {
  const theme = JSON.parse(readFileSync(THEME_JSON, 'utf8')) as { colors: Record<ColorScheme, Colors> };
  return theme.colors;
}

export const HEADER =
  '/* Generated from packages/core/src/theme.json by `pnpm theme:sync`. Do not edit. */';

/** `cardForeground` -> `card-foreground`, the CSS variable's and the Tailwind color's name. */
export function cssName(name: string): string {
  return name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);
}

/** `#1c1c1e` -> `28 28 30`, which `rgb(var(--x) / <alpha-value>)` takes. */
export function rgbChannels(hex: string): string {
  if (!/^#[0-9a-f]{6}$/.test(hex)) throw new Error(`Not a #rrggbb color: ${hex}`);
  return [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16)).join(' ');
}

function variables(colors: Colors, indent: string): string {
  return Object.entries(colors)
    .map(([name, hex]) => `${indent}--${cssName(name)}: ${rgbChannels(hex)};`)
    .join('\n');
}

export function themeCss(colors: Record<ColorScheme, Colors>): string {
  return `${HEADER}
@tailwind base;
@tailwind components;
@tailwind utilities;

:root {
${variables(colors.light, '  ')}
  --radius: 0.625rem;
}

@media (prefers-color-scheme: dark) {
  :root {
${variables(colors.dark, '    ')}
  }
}

/* The web: native form controls and scrollbars follow the scheme, and taps
   act at once, without a double-tap-to-zoom delay or a gray flash. */
html {
  color-scheme: light dark;
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;
}
`;
}
