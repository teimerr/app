import { CLOUD_LOGIN_METHODS, DEFAULT_SERVER_URL, type LoginMethod } from '@teimerr/core';
import { useQueryClient } from '@tanstack/react-query';
import { Link, Redirect } from 'expo-router';
import { useState } from 'react';
import { Platform, View } from 'react-native';

import { Field } from '@/components/field';
import { LoginButtons } from '@/components/login-buttons';
import { Notice } from '@/components/notice';
import { Screen } from '@/components/screen';
import { Spinner } from '@/components/spinner';
import { Button } from '@/components/ui/button';
import { Text } from '@/components/ui/text';
import { useAuth } from '@/lib/auth';
import { messageFor } from '@/lib/errors';
import { takeFlash } from '@/lib/flash';
import { serverName } from '@/lib/format';
import {
  checkServer,
  checkTypedServer,
  serverCheckQuery,
  useServerCheck,
  webServer,
  type ServerCheck,
} from '@/lib/server-info';
import { STORAGE_KEYS, storage } from '@/lib/storage';

export default function SignIn() {
  const { state } = useAuth();
  const [notice] = useState(() => takeFlash('sign-in'));
  if (state.status === 'signed-in') return <Redirect href="/tasks" />;
  const message = notice ?? (state.status === 'signed-out' ? (state.notice ?? null) : null);
  return Platform.OS === 'web' ? <WebSignIn message={message} /> : <PhoneSignIn message={message} />;
}

/** Signs in to `server` with `method`, once its server-info allows it. */
function useSignInTo() {
  const { signIn } = useAuth();
  const [busy, setBusy] = useState<LoginMethod | null>(null);
  const [error, setError] = useState<string | null>(null);
  const start = async (check: () => Promise<ServerCheck>, method: LoginMethod) => {
    setBusy(method);
    setError(null);
    try {
      const checked = await check();
      if (!checked.ok) {
        setError(checked.problem);
      } else if (!checked.methods.includes(method)) {
        setError('This server no longer offers that way to sign in. Choose another.');
      } else {
        await signIn({ server: checked.server, method });
      }
    } catch (cause) {
      setError(messageFor(cause));
    } finally {
      setBusy(null);
    }
  };
  return { busy, error, start };
}

/** The web app belongs to the server that serves it: only that server's methods. */
function WebSignIn({ message }: { message: string | null }) {
  const server = webServer();
  const check = useServerCheck(server);
  const { busy, error, start } = useSignInTo();
  const queryClient = useQueryClient();
  return (
    <Screen title="Sign in to Teimerr">
      {message !== null ? <Notice tone="error">{message}</Notice> : null}
      <Text className="text-muted-foreground">{serverName(server)}</Text>
      {check.data === undefined ? (
        <Spinner />
      ) : check.data.ok ? (
        <LoginButtons
          methods={check.data.methods}
          busy={busy}
          onPress={(method) =>
            void start(() => queryClient.fetchQuery(serverCheckQuery(server)), method)
          }
        />
      ) : (
        <View className="gap-3">
          <Notice tone="error">{check.data.problem}</Notice>
          <Link href="/setup" asChild>
            <Button variant="outline">
              <Text>Set up this server</Text>
            </Button>
          </Link>
        </View>
      )}
      {error !== null ? <Notice tone="error">{error}</Notice> : null}
    </Screen>
  );
}

/**
 * Phones open on Teimerr Cloud with the methods the app ships with, so the
 * first screen isn't blank. Cloud's server-info replaces them when it
 * arrives, and a tap waits for it (decision 0026). A self-hosted server is a
 * smaller step below.
 */
function PhoneSignIn({ message }: { message: string | null }) {
  const [selfHosted, setSelfHosted] = useState(false);
  return (
    <Screen title="Sign in to Teimerr">
      {message !== null ? <Notice tone="error">{message}</Notice> : null}
      {selfHosted ? (
        <SelfHostedSignIn onBack={() => setSelfHosted(false)} />
      ) : (
        <CloudSignIn onSelfHosted={() => setSelfHosted(true)} />
      )}
    </Screen>
  );
}

function CloudSignIn({ onSelfHosted }: { onSelfHosted: () => void }) {
  const queryClient = useQueryClient();
  const cloud = useServerCheck(DEFAULT_SERVER_URL);
  const { busy, error, start } = useSignInTo();
  const methods = cloud.data === undefined ? CLOUD_LOGIN_METHODS : cloud.data.ok ? cloud.data.methods : [];
  return (
    <View className="gap-6">
      <LoginButtons
        methods={methods}
        busy={busy}
        onPress={(method) =>
          void start(() => queryClient.fetchQuery(serverCheckQuery(DEFAULT_SERVER_URL)), method)
        }
      />
      {cloud.data !== undefined && !cloud.data.ok ? <Notice tone="error">{cloud.data.problem}</Notice> : null}
      {error !== null ? <Notice tone="error">{error}</Notice> : null}
      <Button variant="link" onPress={onSelfHosted}>
        <Text>Use a self-hosted server</Text>
      </Button>
    </View>
  );
}

function SelfHostedSignIn({ onBack }: { onBack: () => void }) {
  const [address, setAddress] = useState(() =>
    serverName(storage.getString(STORAGE_KEYS.lastSelfHostedServer) ?? ''),
  );
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState<ServerCheck | null>(null);
  const { busy, error, start } = useSignInTo();

  const connect = async () => {
    if (address.trim() === '') {
      setChecked({ ok: false, problem: 'Enter your server’s address, such as tasks.example.org.' });
      return;
    }
    setChecking(true);
    const result = await checkTypedServer(address);
    setChecking(false);
    setChecked(result);
    if (result.ok) {
      setAddress(serverName(result.server));
      storage.set(STORAGE_KEYS.lastSelfHostedServer, result.server);
    }
  };

  return (
    <View className="gap-6">
      <Field
        label="Server address"
        error={checked !== null && !checked.ok ? checked.problem : null}
        value={address}
        onChangeText={(text) => {
          setAddress(text);
          setChecked(null);
        }}
        onSubmitEditing={() => void connect()}
        placeholder="tasks.example.org…"
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="url"
        spellCheck={false}
        inputMode="url"
        keyboardType="url"
        returnKeyType="go"
      />
      {checked?.ok === true ? (
        <LoginButtons
          methods={checked.methods}
          busy={busy}
          onPress={(method) => void start(() => checkServer(checked.server), method)}
        />
      ) : (
        <Button disabled={checking} onPress={() => void connect()}>
          {checking ? <Spinner tone="primaryForeground" label="Checking the server…" /> : null}
          <Text>Connect</Text>
        </Button>
      )}
      {error !== null ? <Notice tone="error">{error}</Notice> : null}
      <Button variant="link" onPress={onBack}>
        <Text>Back to Teimerr Cloud</Text>
      </Button>
    </View>
  );
}
