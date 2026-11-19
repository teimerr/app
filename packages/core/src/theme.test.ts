import { expect, it } from 'vitest';

import { colors, webFontFamily } from './theme';

// The server builds its error page's CSS from the same file and accepts only
// these forms, so nothing but a color or a font list ends up in its CSS.
const HEX_COLOR = /^#[0-9a-f]{6}$/;
const FONT_LIST = /^[A-Za-z0-9 ,-]+$/;

it('sets every color for light and dark, as #rrggbb', () => {
  for (const scheme of ['light', 'dark'] as const) {
    expect(Object.keys(colors[scheme]).sort()).toEqual(['background', 'muted', 'text']);
    for (const value of Object.values(colors[scheme])) {
      expect(value).toMatch(HEX_COLOR);
    }
  }
});

it('lists web fonts without quotes, ending in a generic family', () => {
  expect(webFontFamily).toMatch(FONT_LIST);
  expect(webFontFamily.endsWith('sans-serif')).toBe(true);
});
