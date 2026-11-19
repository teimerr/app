import { ActivityIndicator } from 'react-native';

import { useColors } from '@/lib/theme';

/** Work in progress. `tone` matches the text it stands in for. */
export function Spinner({
  tone = 'foreground',
  label = 'Loading…',
}: {
  tone?: 'foreground' | 'primaryForeground';
  label?: string;
}) {
  const colors = useColors();
  return <ActivityIndicator color={colors[tone]} aria-label={label} />;
}
