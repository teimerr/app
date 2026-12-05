import { CLOUD_LOGIN_METHODS, DEFAULT_SERVER_URL, normalizeServerUrl, type LoginMethod } from '@teimerr/core';
import { useQueryClient } from '@tanstack/react-query';
import { Link, Redirect } from 'expo-router';
import { useState } from 'react';
import { Platform, View } from 'react-native';

import { Field } from '@/components/field';
import { LoginButtons } from '@/components/login-buttons';
import { Notice } from '@/components/notice';
import { Screen } from '@/components/screen';
import { ServerCard } from '@/components/server-card';
import { Spinner } from '@/components/spinner';
import { Button } from '@/components/ui/button';
import { Text } from '@/components/ui/text';
import { useAuth } from '@/lib/auth';
import { leaveFor } from '@/lib/browser';
import { messageFor } from '@/lib/errors';
import { useFlash } from '@/lib/flash';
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
  const notice = useFlash('sign-in');
  if (state.status === 'signed-in') return <Redirect href="/tasks" />;
  const message = notice ?? (state.status === 'signed-out' ? (state.notice ?? null) : null);
  return Platform.OS === 'web' ? <WebSignIn message={message} /> : <PhoneSignIn message={message} />;
}

/** Signs in to `server` with `method`, once its server-info allows it. */
function useSignInTo({ reportCheckError = false } = {}) {
  const { signIn } = useAuth();
  const [busy, setBusy] = useState<LoginMethod | null>(null);
  const [error, setError] = useState<string | null>(null);
  const start = async (check: () => Promise<ServerCheck>, method: LoginMethod) => {
    setBusy(method);
    setError(null);
    try {
      const checked = await check();
      if (!checked.ok) {
        // The server-info query shows its own failures on Cloud and web.
        if (reportCheckError) setError(checked.problem);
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
  const [switching, setSwitching] = useState(false);
  const server = webServer();
  const check = useServerCheck(server);
  const { busy, error, start } = useSignInTo();
  const queryClient = useQueryClient();
  if (switching) {
    return <WebServerAddress onBack={() => setSwitching(false)} />;
  }
  return (
    <Screen title="Sign in to Teimerr" centered>
      <ServerCard server={server} disabled={busy !== null} onPress={() => setSwitching(true)} />
      {message !== null ? <Notice tone="error">{message}</Notice> : null}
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
        <View className="gap-4">
          <Notice tone="error">{check.data.problem}</Notice>
          <Link href="/setup" asChild>
            <Button variant="outline" className="self-center">
              <Text>Set up this server</Text>
            </Button>
          </Link>
        </View>
      )}
      {error !== null ? <Notice tone="error">{error}</Notice> : null}
    </Screen>
  );
}

/** The destination handles sign-in on its own origin, with its own session cookie. */
function WebServerAddress({ onBack }: { onBack: () => void }) {
  const [address, setAddress] = useState('');
  const [error, setError] = useState<string | null>(null);

  const connect = () => {
    const input = address.trim();
    try {
      const local = /^localhost(?:[:/?#]|$)/i.test(input);
      const server = normalizeServerUrl(local ? `http://${input}` : input);
      leaveFor(`${server}/sign-in`);
    } catch {
      setError('Enter a server address, such as tasks.example.org.');
    }
  };

  return (
    <Screen title="Connect to a different server" centered>
      <ServerAddressField
        address={address}
        error={error}
        onChange={(value) => {
          setAddress(value);
          setError(null);
        }}
        onConnect={connect}
      />
      <Button className="self-center" onPress={connect}>
        <Text>Connect</Text>
      </Button>
      <Button variant="ghost" className="self-center" onPress={onBack}>
        <Text>Back to sign in</Text>
      </Button>
    </Screen>
  );
}

/**
 * Phones open on Teimerr Cloud with the methods the app ships with, so the
 * first screen isn't blank. Cloud's server-info replaces them when it
 * arrives, and a tap waits for it (decision 0026).
 */
function PhoneSignIn({ message }: { message: string | null }) {
  const [selfHosted, setSelfHosted] = useState(false);
  return (
    <Screen title={selfHosted ? 'Connect to a different server' : 'Sign in to Teimerr'} centered>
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
    <View className="gap-4">
      <ServerCard server={DEFAULT_SERVER_URL} disabled={busy !== null} onPress={onSelfHosted} />
      <LoginButtons
        methods={methods}
        busy={busy}
        onPress={(method) =>
          void start(() => queryClient.fetchQuery(serverCheckQuery(DEFAULT_SERVER_URL)), method)
        }
      />
      {cloud.data !== undefined && !cloud.data.ok ? <Notice tone="error">{cloud.data.problem}</Notice> : null}
      {error !== null ? <Notice tone="error">{error}</Notice> : null}
    </View>
  );
}

function SelfHostedSignIn({ onBack }: { onBack: () => void }) {
  const [address, setAddress] = useState(() =>
    storage.getString(STORAGE_KEYS.lastSelfHostedServer) ?? '',
  );
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState<ServerCheck | null>(null);
  const { busy, error, start } = useSignInTo({ reportCheckError: true });

  const connect = async () => {
    // Enter in the field connects too, and loading disables only the button.
    if (checking) return;
    if (address.trim() === '') {
      setChecked({ ok: false, problem: 'Enter your server’s address, such as tasks.example.org.' });
      return;
    }
    setChecking(true);
    const result = await checkTypedServer(address);
    setChecking(false);
    setChecked(result);
    if (result.ok) {
      storage.set(STORAGE_KEYS.lastSelfHostedServer, result.server);
    }
  };

  return (
    <View className="gap-4">
      {checked?.ok === true ? (
        <>
          <ServerCard server={checked.server} disabled={busy !== null} onPress={() => setChecked(null)} />
          <LoginButtons
            methods={checked.methods}
            busy={busy}
            onPress={(method) => void start(() => checkServer(checked.server), method)}
          />
        </>
      ) : (
        <>
          <ServerAddressField
            address={address}
            error={checked?.problem ?? null}
            onChange={(text) => {
              setAddress(text);
              setChecked(null);
            }}
            onConnect={() => void connect()}
          />
          <Button className="self-center" loading={checking && 'Checking the server…'} onPress={() => void connect()}>
            <Text>Connect</Text>
          </Button>
        </>
      )}
      {error !== null ? <Notice tone="error">{error}</Notice> : null}
      <Button variant="ghost" className="self-center" onPress={onBack}>
        <Text>Back to Teimerr Cloud</Text>
      </Button>
    </View>
  );
}

function ServerAddressField({ address, error, onChange, onConnect }: {
  address: string;
  error: string | null;
  onChange: (address: string) => void;
  onConnect: () => void;
}) {
  return (
    <Field
      label="Server address"
      error={error}
      value={address}
      onChangeText={onChange}
      onSubmitEditing={onConnect}
      placeholder="tasks.example.org"
      autoCapitalize="none"
      autoCorrect={false}
      autoComplete="url"
      spellCheck={false}
      inputMode="url"
      keyboardType="url"
      returnKeyType="go"
    />
  );
}
