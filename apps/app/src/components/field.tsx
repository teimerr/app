import { useId, useRef, type ComponentProps, type ComponentRef } from 'react';
import { TextInput, View } from 'react-native';

import { Notice } from '@/components/notice';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

/**
 * A labelled text field. Its label focuses it when pressed, as a web label
 * does, and its error shows right under it.
 */
export function Field({
  label,
  error,
  ...input
}: { label: string; error?: string | null } & ComponentProps<typeof Input>) {
  const id = useId();
  const ref = useRef<ComponentRef<typeof TextInput>>(null);
  return (
    <View className="gap-1.5">
      <Label nativeID={id} onPress={() => ref.current?.focus()}>
        {label}
      </Label>
      <Input
        ref={ref}
        aria-labelledby={id}
        aria-invalid={error ? true : undefined}
        {...input}
      />
      {error ? <Notice tone="error">{error}</Notice> : null}
    </View>
  );
}
