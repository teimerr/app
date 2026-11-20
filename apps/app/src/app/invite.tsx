import { encodeQuery, normalizeServerUrl, type LoginMethod } from '@teimerr/core';
import { Link, router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Platform, View } from 'react-native';

import { LoginButtons } from '@/components/login-buttons';
import { Notice } from '@/components/notice';
import { Screen } from '@/components/screen';
import { Spinner } from '@/components/spinner';
import { Button } from '@/components/ui/button';
import { Text } from '@/components/ui/text';
import { useAuth } from '@/lib/auth';
import { messageFor } from '@/lib/errors';
import { useFlash } from '@/lib/flash';
import { serverName } from '@/lib/format';
import { useServerCheck, webServer } from '@/lib/server-info';

/**
 * Where an invite link lands: `BASE_URL/invite?code=…` in the web app, or
 * `teimerr://invite?server=…&code=…` in the phone app, which the web page
 * offers. It hands the invite to sign-in; the server uses it up when the new
 * account is made (decision 0005).
 */
export default function Invite() {
  const params = useLocalSearchParams<{ code?: string; server?: string }>();
  const server = inviteServer(params.server);
  const code = params.code ?? '';
  const { state, signIn } = useAuth();
  const check = useServerCheck(server);
  const [busy, setBusy] = useState<LoginMethod | null>(null);
  const flash = useFlash('invite');
  // undefined until the person acts: until then, the message /auth left shows.
  const [error, setError] = useState<string | null>();
  const shownError = error === undefined ? flash : error;

  if (server === null || code === '') {
    return (
      <Screen title="Invite">
        <Notice tone="error">This invite link is incomplete. Ask for a new one.</Notice>
      </Screen>
    );
  }

  const start = async (method: LoginMethod) => {
    setBusy(method);
    setError(null);
    try {
      if ((await signIn({ server, method, invite: code }, 'invite')) === 'signed-in') {
        router.replace('/tasks');
      }
    } catch (cause) {
      setError(messageFor(cause));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Screen title="You’re invited to Teimerr">
      <Text className="text-muted-foreground">
        Create your account on {serverName(server)} by signing in. The invite works
        once.
      </Text>
      {state.status === 'signed-in' ? (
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
      {Platform.OS === 'web' ? (
        <View className="gap-1">
          <Text className="text-muted-foreground text-sm">Using Teimerr on a phone?</Text>
          <Link href={`teimerr://invite?${encodeQuery({ server, code })}`} asChild>
            <Button variant="link" className="self-start px-0">
              <Text>Open this invite in the app</Text>
            </Button>
          </Link>
        </View>
      ) : null}
    </Screen>
  );
}

/** The web app's own server, or on phones the one the link names. */
function inviteServer(named: string | undefined): string | null {
  if (Platform.OS === 'web') return webServer();
  try {
    return named === undefined ? null : normalizeServerUrl(named);
  } catch {
    return null;
  }
}
