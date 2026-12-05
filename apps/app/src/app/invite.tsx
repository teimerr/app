import type { LoginMethod } from '@teimerr/core';
import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Platform } from 'react-native';

import { LoginButtons } from '@/components/login-buttons';
import { Notice } from '@/components/notice';
import { Screen } from '@/components/screen';
import { ServerCard } from '@/components/server-card';
import { Spinner } from '@/components/spinner';
import { Text } from '@/components/ui/text';
import { useAuth } from '@/lib/auth';
import { messageFor } from '@/lib/errors';
import { useFlash } from '@/lib/flash';
import { useServerCheck, webServer } from '@/lib/server-info';

export default function Invite() {
  return Platform.OS === 'web' ? (
    <WebInvite />
  ) : (
    <Screen title="Invite">
      <Notice>Open the original invite link in your browser to create your account.</Notice>
    </Screen>
  );
}

function WebInvite() {
  const params = useLocalSearchParams<{ code?: string }>();
  const server = webServer();
  const code = params.code ?? '';
  const { state, signIn } = useAuth();
  const check = useServerCheck(server);
  const [busy, setBusy] = useState<LoginMethod | null>(null);
  const flash = useFlash('invite');
  // undefined until the person acts: until then, the message /auth left shows.
  const [error, setError] = useState<string | null>();
  const shownError = error === undefined ? flash : error;
  const signedIn = state.status === 'signed-in';

  if (code === '') {
    return (
      <Screen
        title="Invite"
        back={signedIn ? { href: '/tasks', label: 'Tasks' } : { href: '/sign-in', label: 'Sign in' }}
      >
        <Notice tone="error">This invite link is incomplete. Ask for a new one.</Notice>
      </Screen>
    );
  }

  const start = async (method: LoginMethod) => {
    setBusy(method);
    setError(null);
    try {
      await signIn({ server, method, invite: code }, 'invite');
    } catch (cause) {
      setError(messageFor(cause));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Screen
      title="You’re invited to Teimerr"
      back={signedIn ? { href: '/account', label: 'Account' } : { href: '/sign-in', label: 'Sign in' }}
    >
      <ServerCard server={server} />
      <Text>Sign in to create your account. This invitation works once.</Text>
      {signedIn ? (
        <Notice>
          You’re signed in already. Signing in here with another account creates that account and
          switches this device to it.
        </Notice>
      ) : null}
      {shownError !== null ? <Notice tone="error">{shownError}</Notice> : null}
      {check.data === undefined ? (
        <Spinner />
      ) : check.data.ok ? (
        <LoginButtons methods={check.data.methods} busy={busy} onPress={(method) => void start(method)} />
      ) : (
        <Notice tone="error">{check.data.problem}</Notice>
      )}
    </Screen>
  );
}
