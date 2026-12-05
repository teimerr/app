import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef } from 'react';
import { Platform } from 'react-native';

import { Screen } from '@/components/screen';
import { Spinner } from '@/components/spinner';
import { useAuth, WebSignInError } from '@/lib/auth';
import { messageFor } from '@/lib/errors';
import { setFlash } from '@/lib/flash';
import { saveSetupProgress } from '@/lib/setup';

/**
 * Where the server sends the browser back after a sign-in (`BASE_URL/auth`,
 * the web client's redirect URI). It swaps the code for tokens and moves on;
 * an error goes back, as a message, to the screen the sign-in started from.
 * On phones, `teimerr://auth` returns to the sheet that opened it, so this
 * screen only passes through.
 */
export default function Auth() {
  const params = useLocalSearchParams<Record<string, string>>();
  const { finishWebSignIn } = useAuth();
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (Platform.OS !== 'web') {
      router.replace('/');
      return;
    }
    finishWebSignIn(params).then(
      (from) => {
        // Setup is done: its progress belongs to a code that's used up now.
        if (from === 'setup') saveSetupProgress(null);
        router.replace('/tasks');
      },
      (error: unknown) => {
        const from = error instanceof WebSignInError ? error.from : 'sign-in';
        setFlash(from, messageFor(error));
        if (from === 'invite' && error instanceof WebSignInError && error.invite !== undefined) {
          router.replace({ pathname: '/invite', params: { code: error.invite } });
        } else {
          router.replace(from === 'setup' ? '/setup' : '/sign-in');
        }
      },
    );
  }, [finishWebSignIn, params]);

  return (
    <Screen title="Signing in…" centered>
      <Spinner label="Signing in…" size="large" />
    </Screen>
  );
}
