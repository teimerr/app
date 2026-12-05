import tokens from './theme.json';

/**
 * The font and colors every Teimerr screen starts from (decision 0022).
 *
 * theme.json is the one place they are set. `pnpm theme:sync` turns it into
 * the CSS variables the app's styles use (apps/app/src/global.css) and copies
 * it to the server, whose error page uses three of the colors; tests keep both
 * in step. App code has no color or font literals of its own [ESLint], and an
 * e2e test checks what the web app renders.
 *
 * The names are those of React Native Reusables (shadcn/ui): `foreground` is
 * the text on `background`, `mutedForeground` secondary text, and so on.
 * The values use the Material 3 surface, text, action and error roles.
 */
export type ColorScheme = 'light' | 'dark';

export type Colors = {
  background: string;
  /** Text on the background. */
  foreground: string;
  card: string;
  cardForeground: string;
  popover: string;
  popoverForeground: string;
  primary: string;
  primaryForeground: string;
  secondary: string;
  secondaryForeground: string;
  /** A quiet background, such as a disabled field's. */
  muted: string;
  /** Secondary text. */
  mutedForeground: string;
  accent: string;
  accentForeground: string;
  destructive: string;
  destructiveForeground: string;
  destructiveContainer: string;
  destructiveContainerForeground: string;
  border: string;
  input: string;
  ring: string;
  scrim: string;
};

export const colors: Record<ColorScheme, Colors> = tokens.colors;

/** The web's font stack. On phones, text uses the platform's system font. */
export const webFontFamily: string = tokens.webFontFamily;
