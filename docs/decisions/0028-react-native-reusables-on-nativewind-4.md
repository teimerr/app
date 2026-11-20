# 0028. Components from React Native Reusables, styled with NativeWind 4

- Status: accepted
- Date: 2026-11-19

## Context

The app needs buttons, inputs, dialogs and the like on iOS, Android and the web. shadcn/ui and Radix render HTML and don't run on phones. React Native Reusables is shadcn's port to React Native: the same copy-into-the-repo components and look, built on `@rn-primitives` (Radix's port), styled with Tailwind classes through NativeWind. NativeWind 5 (Tailwind 4) is a release candidate whose asset registry breaks on Expo SDK 58 (react-native-css#570); NativeWind 4.2 (Tailwind 3) runs on SDK 58, and Reusables' CLI targets it.

## Decision

- Components come from Reusables' CLI (`pnpm dlx @react-native-reusables/cli add …`) into `apps/app/src/components/ui/`, and are then the repo's own code, edited like any other.
- NativeWind 4.2 with Tailwind 3. Tailwind's palette is replaced by the theme's colors (`tailwind.config.js`), which are CSS variables generated from `packages/core/src/theme.json` by `pnpm theme:sync` (0022). The variables hold RGB channels, so a class renders the theme's exact color.
- Light and dark follow the phone's or browser's setting (`darkMode: 'media'`), as the server's error page does.

## Consequences

- Classes can name only theme colors. A class naming Tailwind's palette (`bg-black/50`, `text-white`) would set nothing; an ESLint rule rejects it. The components came with a few, now theme colors.
- react-native-web gives every Text its own font stack, in a stylesheet that wins over classes, so Text, Input and Label set the theme's font inline. The e2e theme test checks what renders.
- Moving to NativeWind 5 once it supports the SDK is a dependency and config change; the components and classes stay.
