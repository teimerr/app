import { View } from 'react-native';

import { Text } from '@/components/ui/text';
import { cn } from '@/lib/utils';

/**
 * A message under a form or at the top of a screen. Errors are announced to
 * screen readers as they appear (role="alert"); other notices politely.
 */
export function Notice({ tone = 'info', children }: { tone?: 'info' | 'error'; children: string }) {
  return (
    <View
      role={tone === 'error' ? 'alert' : 'status'}
      aria-live={tone === 'error' ? 'assertive' : 'polite'}
      className={cn(
        'rounded-md border px-3 py-2',
        tone === 'error' ? 'border-destructive bg-background' : 'border-border bg-muted',
      )}
    >
      <Text className={cn('text-sm', tone === 'error' ? 'text-destructive' : 'text-foreground')}>
        {children}
      </Text>
    </View>
  );
}
