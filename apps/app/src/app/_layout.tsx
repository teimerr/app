import '../global.css';

import { PortalHost } from '@rn-primitives/portal';
import { useQuery } from '@tanstack/react-query';
import { Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { useColorScheme } from 'react-native';

import { AuthProvider, useSession } from '@/lib/auth';
import { reportErrorsFor, stopReportingErrors, withErrorBoundary } from '@/lib/error-reporting';
import { KEYS } from '@/lib/keys';
import { useLiveUpdates } from '@/lib/live';
import { watchConnectivity } from '@/lib/online';
import { registerForPush } from '@/lib/push';
import type { Session } from '@/lib/session';
import { useServerCheck } from '@/lib/server-info';
import { NAV_THEME, useColors } from '@/lib/theme';

function RootLayout() {
  const scheme = useColorScheme() === 'dark' ? 'dark' : 'light';
  const colors = useColors();
  useEffect(() => watchConnectivity(), []);
  return (
    <ThemeProvider value={NAV_THEME[scheme]}>
      <AuthProvider>
        <SignedInWork />
        <StatusBar style="auto" />
        <Stack
          screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}
        />
        <PortalHost />
      </AuthProvider>
    </ThemeProvider>
  );
}

/** What runs while someone is signed in: live updates, push, crash reports. */
function SignedInWork() {
  const session = useSession();
  return session === null ? null : <SessionWork key={session.id} session={session} />;
}

function SessionWork({ session }: { session: Session }) {
  useLiveUpdates(session);
  // Registers this device for notifications on every start: tokens can change.
  useQuery({
    queryKey: KEYS.pushStatus,
    queryFn: () => registerForPush(session.api),
    staleTime: Infinity,
    meta: { persist: false },
  });
  const check = useServerCheck(session.server);
  const reporting = check.data?.ok === true ? check.data.info.app_error_reporting : null;
  const dsn = reporting?.sentry_dsn;
  const environment = reporting?.environment;
  useEffect(() => {
    if (dsn === undefined) return undefined;
    reportErrorsFor(dsn, environment);
    return stopReportingErrors;
  }, [dsn, environment]);
  return null;
}

export default withErrorBoundary(RootLayout);
