import { decodeQuery } from '@teimerr/core';
import { useQuery } from '@tanstack/react-query';
import { Link, Redirect, router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useState } from 'react';
import { Linking, Platform, View } from 'react-native';

import { Field } from '@/components/field';
import { Notice } from '@/components/notice';
import { Screen, Section } from '@/components/screen';
import { Spinner } from '@/components/spinner';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import { Text } from '@/components/ui/text';
import {
  useCreateInvite,
  useDeleteAccount,
  useDeviceSessions,
  useInvites,
  useMe,
  useRevokeInvite,
  useRevokeSession,
  useSetupLink,
  useTestPush,
} from '@/lib/account';
import type { ApiClient } from '@/lib/api';
import { useAuth, useSession } from '@/lib/auth';
import { messageFor } from '@/lib/errors';
import { formatDate, serverName } from '@/lib/format';
import { KEYS } from '@/lib/keys';
import { PUSH_SUPPORTED, type PushStatus } from '@/lib/push';
import { shareLink } from '@/lib/share';

/** The account: devices, notifications, sign out and delete; for admins, invites and setup. */
export default function Account() {
  const session = useSession();
  if (session === null) return <Redirect href="/" />;
  return <AccountScreen key={session.id} api={session.api} server={session.server} />;
}

function AccountScreen({ api, server }: { api: ApiClient; server: string }) {
  const me = useMe(api);
  const { signOut } = useAuth();
  return (
    <Screen
      title="Account"
      aside={
        <Link href="/tasks" asChild>
          <Button variant="ghost" size="sm">
            <Text>Tasks</Text>
          </Button>
        </Link>
      }
    >
      {me.data === undefined ? (
        me.error !== null ? (
          <Notice tone="error">{messageFor(me.error)}</Notice>
        ) : (
          <Spinner />
        )
      ) : (
        <View className="gap-1">
          <Text className="font-medium">{me.data.display_name ?? me.data.email}</Text>
          <Text className="text-muted-foreground text-sm">
            {me.data.email} · {serverName(server)}
            {me.data.role === 'admin' ? ' · admin' : ''}
          </Text>
        </View>
      )}
      <Notifications api={api} />
      <Devices api={api} />
      {me.data?.role === 'admin' ? <Admin api={api} /> : null}
      <Separator />
      <View className="gap-3">
        <Button variant="outline" onPress={() => void signOut()}>
          <Text>Sign out</Text>
        </Button>
        <DeleteAccount api={api} />
      </View>
    </Screen>
  );
}

function Notifications({ api }: { api: ApiClient }) {
  const status = useQuery<PushStatus>({ queryKey: KEYS.pushStatus, enabled: false });
  const { mutate: sendTestPush, isPending: sending, data: sent, error: sendError } = useTestPush(api);
  return (
    <Section title="Notifications">
      {PUSH_SUPPORTED ? (
        <Text className="text-muted-foreground text-sm">
          {status.data === 'on'
            ? 'This device gets notifications.'
            : status.data === 'denied'
              ? 'Notifications are off for Teimerr in this device’s settings.'
              : 'This device can’t get notifications (a development build with push set up is needed).'}
        </Text>
      ) : (
        <Text className="text-muted-foreground text-sm">
          Notifications go to the account’s phones. Send a test to check they arrive.
        </Text>
      )}
      <View className="flex-row flex-wrap gap-3">
        <Button variant="outline" disabled={sending} onPress={() => sendTestPush()}>
          {sending ? <Spinner label="Sending…" /> : null}
          <Text>Send a test notification</Text>
        </Button>
        {status.data === 'denied' ? (
          <Button variant="ghost" onPress={() => void Linking.openSettings()}>
            <Text>Open settings</Text>
          </Button>
        ) : null}
      </View>
      {sent !== undefined ? (
        <Notice>{sent.devices === 1 ? 'Sent to 1 device.' : `Sent to ${sent.devices} devices.`}</Notice>
      ) : null}
      {sendError !== null ? <Notice tone="error">{messageFor(sendError)}</Notice> : null}
    </Section>
  );
}

function Devices({ api }: { api: ApiClient }) {
  const sessions = useDeviceSessions(api);
  const { mutate: revoke, isPending: revoking, error: revokeError } = useRevokeSession(api);
  return (
    <Section title="Signed-in devices">
      {sessions.data === undefined ? (
        <Spinner />
      ) : (
        <View role="list" aria-label="Signed-in devices" className="gap-3">
          {sessions.data.map((device) => (
            <View key={device.id} role="listitem" className="flex-row items-center justify-between gap-3">
              <View className="flex-1">
                <Text>{device.device_name ?? clientName(device.client)}</Text>
                <Text className="text-muted-foreground text-sm">
                  {device.current
                    ? 'This device'
                    : `Last used ${formatDate(device.last_used_at)}`}
                </Text>
              </View>
              {device.current ? null : (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={revoking}
                  aria-label={`Sign out ${device.device_name ?? clientName(device.client)}`}
                  onPress={() => revoke(device.id)}
                >
                  <Text>Sign out</Text>
                </Button>
              )}
            </View>
          ))}
        </View>
      )}
      {revokeError !== null ? <Notice tone="error">{messageFor(revokeError)}</Notice> : null}
    </Section>
  );
}

function clientName(client: 'ios' | 'android' | 'web'): string {
  return { ios: 'iPhone or iPad', android: 'Android device', web: 'Web browser' }[client];
}

function Admin({ api }: { api: ApiClient }) {
  const invites = useInvites(api, true);
  const create = useCreateInvite(api);
  const { mutate: createInviteFor } = create;
  const { mutate: revokeInvite, isPending: revokingInvite } = useRevokeInvite(api);
  const setupLink = useSetupLink(api);
  const { mutate: openSetup } = setupLink;
  const [email, setEmail] = useState('');
  const [shared, setShared] = useState<string | null>(null);

  const createInvite = () => {
    setShared(null);
    createInviteFor(email.trim() === '' ? null : email.trim(), { onSuccess: () => setEmail('') });
  };
  const changeProvider = () =>
    openSetup(undefined, {
      onSuccess: ({ url }) => {
        if (Platform.OS === 'web') {
          router.push({ pathname: '/setup', params: { code: decodeQuery(url)['code'] ?? '' } });
        } else {
          void WebBrowser.openBrowserAsync(url);
        }
      },
    });
  const open = invites.data?.filter((invite) => invite.used_at === null) ?? [];

  return (
    <>
      <Section title="Invites">
        <Text className="text-muted-foreground text-sm">
          An invite link lets one person create an account. It works once, for 7 days.
        </Text>
        <Field
          label="Email (optional)"
          value={email}
          onChangeText={setEmail}
          placeholder="ada@example.org…"
          autoCapitalize="none"
          autoComplete="off"
          autoCorrect={false}
          spellCheck={false}
          inputMode="email"
          keyboardType="email-address"
          onSubmitEditing={createInvite}
        />
        <Text className="text-muted-foreground text-sm">
          With an email, only someone who signs in with that address can use the link.
        </Text>
        <Button disabled={create.isPending} onPress={createInvite}>
          {create.isPending ? <Spinner tone="primaryForeground" label="Creating…" /> : null}
          <Text>Create invite link</Text>
        </Button>
        {create.data !== undefined ? (
          <View className="border-border gap-2 rounded-md border p-3">
            <Text selectable className="break-all text-sm" aria-label="Invite link">
              {create.data.url}
            </Text>
            <Button
              variant="outline"
              size="sm"
              onPress={() => {
                const { url } = create.data;
                void shareLink(url).then((how) =>
                  setShared(
                    how === 'copied'
                      ? 'Copied.'
                      : how === 'failed'
                        ? 'This browser won’t copy here. Select the link above and copy it.'
                        : null,
                  ),
                );
              }}
            >
              <Text>{Platform.OS === 'web' ? 'Copy link' : 'Share link'}</Text>
            </Button>
            {shared !== null ? <Notice>{shared}</Notice> : null}
          </View>
        ) : null}
        {create.error !== null ? <Notice tone="error">{messageFor(create.error)}</Notice> : null}
        {open.length > 0 ? (
          <View role="list" aria-label="Open invites" className="gap-3">
            {open.map((invite) => (
              <View key={invite.id} role="listitem" className="flex-row items-center justify-between gap-3">
                <View className="flex-1">
                  <Text>{invite.email ?? 'Anyone with the link'}</Text>
                  <Text className="text-muted-foreground text-sm">
                    Until {formatDate(invite.expires_at)}
                  </Text>
                </View>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={revokingInvite}
                  aria-label={`Revoke the invite for ${invite.email ?? 'anyone with the link'}`}
                  onPress={() => revokeInvite(invite.id)}
                >
                  <Text>Revoke</Text>
                </Button>
              </View>
            ))}
          </View>
        ) : null}
      </Section>
      <Section title="Login provider">
        <Text className="text-muted-foreground text-sm">
          Change how people sign in to this server. The new provider is saved only after you sign in
          with it.
        </Text>
        <Button variant="outline" disabled={setupLink.isPending} onPress={changeProvider}>
          {setupLink.isPending ? <Spinner label="Opening setup…" /> : null}
          <Text>Change login provider</Text>
        </Button>
        {setupLink.error !== null ? <Notice tone="error">{messageFor(setupLink.error)}</Notice> : null}
      </Section>
    </>
  );
}

function DeleteAccount({ api }: { api: ApiClient }) {
  const { mutate: deleteAccount, isPending: deleting, error: deleteError } = useDeleteAccount(api);
  const { signOut } = useAuth();
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant="destructive">
          <Text>Delete account…</Text>
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete your account?</AlertDialogTitle>
          <AlertDialogDescription>
            Your tasks and everything else in the account are deleted, on every device. This can’t be
            undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {deleteError !== null ? <Notice tone="error">{messageFor(deleteError)}</Notice> : null}
        <AlertDialogFooter>
          <AlertDialogCancel>
            <Text>Cancel</Text>
          </AlertDialogCancel>
          <AlertDialogAction
            className="bg-destructive"
            disabled={deleting}
            onPress={() => deleteAccount(undefined, { onSuccess: () => void signOut() })}
          >
            <Text className="text-destructive-foreground">Delete account</Text>
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
