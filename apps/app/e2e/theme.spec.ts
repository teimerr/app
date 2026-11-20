import { colors, webFontFamily, type ColorScheme } from '@teimerr/core';

import { expect, test } from './fixtures';

// The server's error page takes its font and colors from the same theme.json
// (decision 0022). This checks the web app really renders them, so the two
// can't drift: a screen that hard-codes its own look fails here.

function rgb(hex: string): string {
  const [r, g, b] = [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16));
  return `rgb(${r}, ${g}, ${b})`;
}

function fontList(value: string): string {
  return value.replaceAll('"', '').replaceAll(/\s*,\s*/g, ',');
}

for (const scheme of ['light', 'dark'] as const satisfies readonly ColorScheme[]) {
  test(`the web app renders the theme's font and ${scheme} colors`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto('/sign-in');
    const heading = page.getByRole('heading', { level: 1, name: 'Sign in to Teimerr' });
    await expect(heading).toBeVisible();

    const rendered = await heading.evaluate((element) => {
      // The nearest ancestor that paints a background is what the person sees behind the text.
      let node: Element | null = element;
      let background = 'rgba(0, 0, 0, 0)';
      while (node && background === 'rgba(0, 0, 0, 0)') {
        background = getComputedStyle(node).backgroundColor;
        node = node.parentElement;
      }
      const style = getComputedStyle(element);
      return { background, color: style.color, fontFamily: style.fontFamily };
    });

    expect(rendered.background).toBe(rgb(colors[scheme].background));
    expect(rendered.color).toBe(rgb(colors[scheme].foreground));
    expect(fontList(rendered.fontFamily)).toBe(fontList(webFontFamily));
  });
}
