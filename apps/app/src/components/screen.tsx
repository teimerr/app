import type { ReactNode } from 'react';
import { Platform, ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Text } from '@/components/ui/text';

/** A screen's frame: one column, a heading, room for the system bars. */
export function Screen({
  title,
  aside,
  children,
}: {
  title: string;
  /** Next to the heading, such as a link to another screen. */
  aside?: ReactNode;
  children: ReactNode;
}) {
  const insets = useSafeAreaInsets();
  return (
    <ScrollView
      className="bg-background flex-1"
      contentContainerClassName="items-center px-4 py-8"
      // iOS keeps content clear of the notch and home indicator itself;
      // Android draws edge to edge, so the insets become padding there.
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={
        Platform.OS === 'android'
          ? { paddingTop: insets.top + 32, paddingBottom: insets.bottom + 32 }
          : undefined
      }
      keyboardShouldPersistTaps="handled"
    >
      <View role="main" className="w-full max-w-md gap-6">
        <View className="flex-row items-center justify-between gap-4">
          <Text role="heading" aria-level={1} className="text-2xl font-semibold">
            {title}
          </Text>
          {aside}
        </View>
        {children}
      </View>
    </ScrollView>
  );
}

/** A titled group of a screen's content. */
export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View className="gap-3">
      <Text role="heading" aria-level={2} className="text-lg font-semibold">
        {title}
      </Text>
      {children}
    </View>
  );
}
