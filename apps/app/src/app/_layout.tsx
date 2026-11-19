import { Stack } from 'expo-router';

import { useColors } from '../theme';

export default function RootLayout() {
  const colors = useColors();
  return (
    <Stack
      screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}
    />
  );
}
