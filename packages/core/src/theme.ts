import tokens from './theme.json';

/**
 * The font and colors every Teimerr screen starts from (decision 0022).
 *
 * theme.json is the one place they are set. The app reads them from here, and
 * the server's error page from a copy of the file that a server test keeps
 * equal (`pnpm theme:sync` copies it). App code has no color or font literals
 * of its own [ESLint], and an e2e test checks what the web app renders.
 *
 * The values are placeholders until the app gets its design.
 */
export type ColorScheme = 'light' | 'dark';

export type Colors = {
  background: string;
  text: string;
  /** Secondary text. */
  muted: string;
};

export const colors: Record<ColorScheme, Colors> = tokens.colors;

/** The web's font stack. On phones, text uses the platform's system font. */
export const webFontFamily: string = tokens.webFontFamily;
