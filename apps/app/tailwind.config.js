// Every color is a theme color: `pnpm theme:sync` writes them as CSS variables
// into src/global.css, from packages/core/src/theme.json (decision 0022).
const theme = require('../../packages/core/src/theme.json');

const kebab = (name) => name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);
const themeColors = Object.fromEntries(
  Object.keys(theme.colors.light).map((name) => [
    kebab(name),
    `rgb(var(--${kebab(name)}) / <alpha-value>)`,
  ]),
);

/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./src/**/*.{ts,tsx}'],
  presets: [require('nativewind/preset')],
  // The phone's or browser's setting, as the server's error page does.
  darkMode: 'media',
  theme: {
    // Only the theme's colors exist, so a class can't pick one of its own.
    colors: { transparent: 'transparent', current: 'currentColor', ...themeColors },
    extend: {
      borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
      },
      fontFamily: { sans: theme.webFontFamily.split(', ') },
    },
  },
  plugins: [require('tailwindcss-animate')],
};
