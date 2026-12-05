import type { Colors } from '@teimerr/core';
import { ActivityIndicator } from 'react-native';

import { useColors } from '@/lib/theme';

/** Work in progress. `tone` matches the text it stands in for. */
export function Spinner({
  tone = 'foreground',
  label = 'Loading…',
  size = 'small',
}: {
  tone?: keyof Colors;
  label?: string;
  size?: 'small' | 'large';
}) {
  const colors = useColors();
  return <ActivityIndicator size={size} color={colors[tone]} aria-label={label} />;
}
