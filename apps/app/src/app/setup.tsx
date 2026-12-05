import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Platform, View } from 'react-native';

import { CopyValue } from '@/components/copy-value';
import { Field } from '@/components/field';
import { LoginButton } from '@/components/login-buttons';
import { Notice } from '@/components/notice';
import { Screen } from '@/components/screen';
import { ServerCard } from '@/components/server-card';
import { Button } from '@/components/ui/button';
import { Text } from '@/components/ui/text';
import { useAuth } from '@/lib/auth';
import { messageFor } from '@/lib/errors';
import { useFlash } from '@/lib/flash';
import { webServer } from '@/lib/server-info';
import {
  carryCode,
  loadSetupProgress,
  saveSetupProgress,
  setupApi,
  useCarriedCode,
  type SetupProgress,
} from '@/lib/setup';

/**
 * /setup: add or change the server's login provider (decisions 0005, 0015).
 *
 * 1. The setup code, from the server's log, `teimerr setup-code`, or the
 *    link an admin's account screen opens (it arrives in the address).
 * 2. The provider's client, with the redirect URI to register at the provider.
 * 3. A test sign-in through it. Only once that works does the server save the
 *    provider; whoever set up a new server becomes its admin and is signed in.
 *
 * Setup runs in the web app, which the server serves. Phones show where to go.
 */
export default function Setup() {
  if (Platform.OS !== 'web') {
    return (
      <Screen title="Set up a server" back={{ href: '/sign-in', label: 'Sign in' }}>
        <Text>
          Setup runs in a browser. Open your server’s address followed by /setup, for example
          tasks.example.org/setup.
        </Text>
      </Screen>
    );
  }
  return <WebSetup />;
}

function WebSetup() {
  const server = webServer();
  const { state } = useAuth();
  const api = setupApi(server);
  const params = useLocalSearchParams<{ code?: string }>();
  // A code in the address (an admin's link) starts setup over. It is taken
  // out of the address at once, so it doesn't stay in the history.
  useEffect(() => {
    if (params.code === undefined) return;
    saveSetupProgress(null);
    carryCode(params.code);
    router.replace('/setup');
  }, [params.code]);
  const carried = useCarriedCode();
  const [code, setCode] = useState(() => params.code ?? carried ?? '');
  // Otherwise carry on where a failed test sign-in left off.
  const [progress, setProgress] = useState<SetupProgress | null>(() =>
    params.code === undefined ? loadSetupProgress() : null,
  );
  const flash = useFlash('setup');
  // undefined until the person acts: until then, the message /auth left shows.
  const [error, setError] = useState<string | null>();
  const shownError = error === undefined ? flash : error;

  const remember = (next: SetupProgress | null) => {
    saveSetupProgress(next);
    setProgress(next);
  };

  return (
    <Screen
      title="Set up this server"
      back={
        state.status === 'signed-in'
          ? { href: '/account', label: 'Account' }
          : { href: '/sign-in', label: 'Sign in' }
      }
    >
      <ServerCard server={server} />
      {shownError !== null ? <Notice tone="error">{shownError}</Notice> : null}
      {progress === null ? (
        <CodeStep
          code={code}
          onChange={setCode}
          enter={async () => {
            setError(null);
            try {
              const info = await api.enterCode(code);
              remember({ code, info, clientId: '' });
            } catch (cause) {
              setError(messageFor(cause));
            }
          }}
        />
      ) : (
        <ProviderStep
          progress={progress}
          onError={setError}
          onClientId={(clientId) => remember({ ...progress, clientId })}
          onStartOver={() => {
            setError(null);
            setCode('');
            remember(null);
          }}
        />
      )}
    </Screen>
  );
}

function CodeStep({ code, onChange, enter }: { code: string; onChange: (code: string) => void; enter: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const submit = async () => {
    // Enter in the field submits too, and loading disables only the button.
    if (busy) return;
    if (code.trim() === '') {
      setMissing(true);
      return;
    }
    setBusy(true);
    await enter();
    setBusy(false);
  };
  return (
    <View className="gap-4">
      <Text>
        A new server writes a setup code to its log when it starts. On a running server,{' '}
        <Text className="font-medium">teimerr setup-code</Text> prints a new one.
      </Text>
      <Field
        label="Setup code"
        error={missing ? 'Enter the setup code from the server’s log.' : null}
        value={code}
        onChangeText={(text) => {
          onChange(text);
          setMissing(false);
        }}
        onSubmitEditing={() => void submit()}
        placeholder="XXXXX-XXXXX-XXXXX-XXXXX…"
        autoCapitalize="characters"
        autoCorrect={false}
        autoComplete="off"
        spellCheck={false}
      />
      <Button className="self-center" loading={busy && 'Checking the code…'} onPress={() => void submit()}>
        <Text>Check code</Text>
      </Button>
    </View>
  );
}

function ProviderStep({
  progress,
  onError,
  onClientId,
  onStartOver,
}: {
  progress: SetupProgress;
  onError: (message: string | null) => void;
  onClientId: (clientId: string) => void;
  onStartOver: () => void;
}) {
  const { signIn } = useAuth();
  const server = webServer();
  // Phase 0 offers Google only; the server lists what it can set up.
  const provider = progress.info.providers[0];
  const [clientId, setClientId] = useState(progress.clientId);
  const [secret, setSecret] = useState('');
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);

  if (provider === undefined) {
    return <Notice tone="error">This server offers no login provider to set up.</Notice>;
  }

  const test = async () => {
    if (clientId.trim() === '' || secret.trim() === '') {
      setMissing(true);
      return;
    }
    setBusy(true);
    onError(null);
    onClientId(clientId.trim());
    try {
      await setupApi(server).provideToTest({
        code: progress.code,
        kind: provider.kind,
        client_id: clientId.trim(),
        client_secret: secret.trim(),
      });
      await signIn({ server, method: provider.kind, setupCode: progress.code }, 'setup');
    } catch (cause) {
      onError(messageFor(cause));
      setBusy(false);
    }
  };

  return (
    <View className="gap-4">
      <Text>
        {progress.info.purpose === 'admin'
          ? 'Enter the new Google client. Signing in with it here saves it. Nobody’s account changes.'
          : 'In your Google Cloud project, create an OAuth client of type “Web application” and add this redirect URI to it.'}
      </Text>
      <CopyValue label="Redirect URI" value={provider.redirect_uri} action={Platform.OS === 'web' ? 'Copy' : 'Share'} />
      <Field
        label="Client ID"
        error={missing && clientId.trim() === '' ? 'Enter the client ID.' : null}
        value={clientId}
        onChangeText={setClientId}
        placeholder="1234-abcd.apps.googleusercontent.com…"
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="off"
        spellCheck={false}
      />
      <Field
        label="Client secret"
        error={missing && secret.trim() === '' ? 'Enter the client secret.' : null}
        value={secret}
        onChangeText={setSecret}
        onSubmitEditing={() => void test()}
        secureTextEntry
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="off"
        spellCheck={false}
      />
      {progress.info.purpose !== 'admin' ? <Text>Sign in to test the client and finish setup.</Text> : null}
      <LoginButton method={provider.kind} disabled={busy} busy={busy} onPress={() => void test()} />
      <Button variant="ghost" className="self-center" onPress={onStartOver}>
        <Text>Use another setup code</Text>
      </Button>
    </View>
  );
}
