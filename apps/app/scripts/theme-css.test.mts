import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { colors } from '../../../packages/core/src/theme.ts';
import { cssName, rgbChannels, themeColors, themeCss } from './theme-css.mts';

describe('the theme as CSS variables', () => {
  it('names each color as Tailwind and Reusables do', () => {
    expect(cssName('mutedForeground')).toBe('muted-foreground');
    expect(cssName('background')).toBe('background');
  });

  it('writes each color as exact RGB channels', () => {
    expect(rgbChannels('#1c1c1e')).toBe('28 28 30');
    expect(() => rgbChannels('#fff')).toThrow();
  });

  it('is what src/global.css holds; run `pnpm theme:sync` after changing theme.json', () => {
    const committed = readFileSync(join(import.meta.dirname, '..', 'src', 'global.css'), 'utf8');

    expect(committed).toBe(themeCss(themeColors()));
  });

  it('reads the colors the app reads', () => {
    expect(themeColors()).toEqual(colors);
  });
});
