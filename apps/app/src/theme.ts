import { colors, webFontFamily, type Colors } from '@teimerr/core';
import { Platform, useColorScheme, type TextStyle } from 'react-native';

/** The theme's colors for the phone's or browser's light or dark setting. */
export function useColors(): Colors {
  return colors[useColorScheme() === 'dark' ? 'dark' : 'light'];
}

/** The theme's font on the web; phones keep their system font. */
export const fontStyle: TextStyle = Platform.OS === 'web' ? { fontFamily: webFontFamily } : {};
