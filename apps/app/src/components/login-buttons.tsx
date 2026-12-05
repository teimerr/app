import { loginMethodLabel, type LoginMethod } from '@teimerr/core';
import { Image, useColorScheme, View } from 'react-native';

import googleSignInArtwork from '@/assets/google-sign-in.json';
import { Button } from '@/components/ui/button';
import { Text } from '@/components/ui/text';

/**
 * One button per login method. The tapped one shows a spinner in place of its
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
  const scheme = useColorScheme() === 'dark' ? 'dark' : 'light';
  if (method === 'google') {
    // The approved Google pill artwork is embedded to avoid a second request on web.
    return (
      <Button
        variant="ghost"
        className="group max-w-full self-center p-0"
        aria-label="Sign in with Google"
        disabled={disabled}
        loading={busy && 'Signing in…'}
        onPress={onPress}
      >
        <Image
          source={{ uri: googleSignInArtwork[scheme] }}
          // Faded behind the spinner, like a label is hidden, so the pill keeps its outline.
          style={{ width: 198, maxWidth: '100%', height: 44, opacity: busy ? 0.15 : 1 }}
          resizeMode="contain"
          fadeDuration={0}
          aria-hidden
        />
        {!disabled ? (
          <View
            className="absolute inset-0 rounded-full group-hover:bg-foreground/10 group-active:bg-foreground/15"
            pointerEvents="none"
            aria-hidden
          />
        ) : null}
      </Button>
    );
  }
  return (
    <Button className="self-center" disabled={disabled} loading={busy && 'Signing in…'} onPress={onPress}>
      <Text>{loginMethodLabel(method)}</Text>
    </Button>
  );
}
