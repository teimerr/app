import { colors, webFontFamily, type Colors } from '@teimerr/core';
import { DarkTheme, DefaultTheme, type Theme } from 'expo-router';
import { Platform, useColorScheme, type TextStyle } from 'react-native';

/**
 * The theme for code that takes colors as values rather than classes. Classes
 * (`bg-background`, `text-muted-foreground`) are the usual way; both come from
 * @teimerr/core's theme.json (decision 0022).
 */

/** The theme's colors for the phone's or browser's light or dark setting. */
export function useColors(): Colors {
  return colors[useColorScheme() === 'dark' ? 'dark' : 'light'];
}

/** The theme's font on the web; phones keep their system font. */
export const fontStyle: TextStyle = Platform.OS === 'web' ? { fontFamily: webFontFamily } : {};

function navigationTheme(base: Theme, scheme: Colors): Theme {
  return {
    ...base,
    colors: {
      background: scheme.background,
      border: scheme.border,
      card: scheme.card,
      notification: scheme.destructive,
      primary: scheme.primary,
      text: scheme.foreground,
    },
  };
}

/** React Navigation's theme (headers, screen backgrounds), as React Native Reusables expects it. */
export const NAV_THEME: Record<'light' | 'dark', Theme> = {
  light: navigationTheme(DefaultTheme, colors.light),
  dark: navigationTheme(DarkTheme, colors.dark),
};
