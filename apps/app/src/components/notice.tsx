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
        'border-s-[3px] px-4 py-3.5',
        tone === 'error' ? 'border-destructive bg-destructive-container' : 'border-muted-foreground bg-card',
      )}
    >
      <Text className={tone === 'error' ? 'text-destructive-container-foreground' : undefined}>
        {children}
      </Text>
    </View>
  );
}
