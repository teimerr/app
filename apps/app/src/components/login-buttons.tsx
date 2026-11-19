import { loginMethodLabel, type LoginMethod } from '@teimerr/core';
import { View } from 'react-native';

import { Spinner } from '@/components/spinner';
import { Button } from '@/components/ui/button';
import { Text } from '@/components/ui/text';

/**
 * One button per login method. The tapped one shows a spinner next to its
 * label while the app checks the server and opens the provider; the others
 * wait.
 */
export function LoginButtons({
  methods,
  busy,
  onPress,
}: {
  methods: readonly LoginMethod[];
  busy: LoginMethod | null;
  onPress: (method: LoginMethod) => void;
}) {
  return (
    <View className="gap-3">
      {methods.map((method) => (
        <Button
          key={method}
          size="lg"
          disabled={busy !== null}
          aria-busy={busy === method}
          onPress={() => onPress(method)}
        >
          {busy === method ? <Spinner tone="primaryForeground" label="Signing in…" /> : null}
          <Text>{loginMethodLabel(method)}</Text>
        </Button>
      ))}
    </View>
  );
}
