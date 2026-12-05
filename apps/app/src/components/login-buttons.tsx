import { loginMethodLabel, type LoginMethod } from '@teimerr/core';
import { Image, useColorScheme, View } from 'react-native';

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
    <View className="items-center gap-4">
      {methods.map((method) => (
        <LoginButton
          key={method}
          method={method}
          disabled={busy !== null}
          busy={busy === method}
          onPress={() => onPress(method)}
        />
      ))}
    </View>
  );
}

export function LoginButton({
  method,
  disabled,
  busy,
  onPress,
}: {
  method: LoginMethod;
  disabled: boolean;
  busy: boolean;
  onPress: () => void;
}) {
  const dark = useColorScheme() === 'dark';
  if (method === 'google') {
    // The light and dark pill artwork is from the Google sign-in branding kit.
    const artwork = dark
      ? require('@/assets/google-sign-in-dark.png')
      : require('@/assets/google-sign-in-light.png');
    return (
      <Button
        variant="ghost"
        className="max-w-full self-center p-0"
        aria-label="Sign in with Google"
        aria-busy={busy}
        disabled={disabled}
        onPress={onPress}
      >
        <Image
          source={artwork}
          style={{ width: 198, maxWidth: '100%', height: 44 }}
          resizeMode="contain"
          aria-hidden
        />
        {busy ? (
          <View className="bg-background/85 absolute inset-0 items-center justify-center rounded-full">
            <Spinner label="Signing in…" />
          </View>
        ) : null}
      </Button>
    );
  }
  return (
    <Button className="self-center" disabled={disabled} aria-busy={busy} onPress={onPress}>
      {busy ? <Spinner tone="primaryForeground" label="Signing in…" /> : null}
      <Text>{loginMethodLabel(method)}</Text>
    </Button>
  );
}
