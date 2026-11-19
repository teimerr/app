import '../global.css';

import { PortalHost } from '@rn-primitives/portal';
import { defaultShouldDehydrateQuery, useQuery } from '@tanstack/react-query';
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client';
import { Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { useColorScheme } from 'react-native';

import { AuthProvider, useSession } from '@/lib/auth';
import { reportErrorsFor, withErrorBoundary } from '@/lib/error-reporting';
import { KEYS } from '@/lib/keys';
import { useLiveUpdates } from '@/lib/live';
import { watchConnectivity } from '@/lib/online';
import { registerForPush } from '@/lib/push';
import { PERSIST_MAX_AGE_MS, persister, queryClient, shouldKeepMutation } from '@/lib/query';
import { useServerCheck } from '@/lib/server-info';
import { NAV_THEME, useColors } from '@/lib/theme';

function RootLayout() {
  const scheme = useColorScheme() === 'dark' ? 'dark' : 'light';
  const colors = useColors();
  useEffect(() => watchConnectivity(), []);
  return (
    <ThemeProvider value={NAV_THEME[scheme]}>
      <PersistQueryClientProvider
        client={queryClient}
        persistOptions={{
          persister,
          maxAge: PERSIST_MAX_AGE_MS,
          dehydrateOptions: {
            shouldDehydrateQuery: (query) =>
              query.meta?.['persist'] !== false && defaultShouldDehydrateQuery(query),
            shouldDehydrateMutation: shouldKeepMutation,
          },
        }}
      >
        <AuthProvider>
          <SignedInWork />
          <StatusBar style="auto" />
          <Stack
            screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}
          />
          <PortalHost />
        </AuthProvider>
      </PersistQueryClientProvider>
    </ThemeProvider>
  );
}

/** What runs while someone is signed in: live updates, push, crash reports. */
function SignedInWork() {
  const session = useSession();
  useLiveUpdates(session);
  // Registers this device for notifications on every start: tokens can change.
  useQuery({
    queryKey: KEYS.pushStatus,
    queryFn: () => (session === null ? 'unavailable' : registerForPush(session.api)),
    enabled: session !== null,
    staleTime: Infinity,
    meta: { persist: false },
  });
  const check = useServerCheck(session?.server ?? null);
  useEffect(() => {
    if (check.data?.ok === true) reportErrorsFor(check.data.info);
  }, [check.data]);
  return null;
}

export default withErrorBoundary(RootLayout);
