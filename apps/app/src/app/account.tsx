import { decodeQuery } from "@teimerr/core";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { Redirect, router } from "expo-router";
import * as WebBrowser from "expo-web-browser";
import { useEffect, useState, type ReactNode } from "react";
import { Linking, Platform, View } from "react-native";

import { CreateInviteDialog } from "@/components/create-invite-dialog";
import { Notice } from "@/components/notice";
import { Screen, Section } from "@/components/screen";
import { ServerCard } from "@/components/server-card";
import { Spinner } from "@/components/spinner";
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
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Text } from "@/components/ui/text";
import {
  pushStatusQuery,
  useDeleteAccount,
  useDeviceSessions,
  useInvites,
  useMe,
  useRevokeInvite,
  useRevokeSession,
  useSetupLink,
  useTestPush,
} from "@/lib/account";
import type { ApiClient } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { messageFor, OfflineError } from "@/lib/errors";
import { formatDate } from "@/lib/format";
import { PUSH_SUPPORTED } from "@/lib/push";

const BACK = { href: "/tasks", label: "Tasks" } as const;

/** The account: devices, notifications, sign out and delete; for admins, invites and setup. */
export default function Account() {
  const { state } = useAuth();
  if (state.status === "loading") return <AccountLoading />;
  if (state.status !== "signed-in") return <Redirect href="/" />;
  return <AccountScreen key={state.session.id} api={state.session.api} server={state.session.server} />;
}

function AccountLoading() {
  return (
    <Screen title="Account" back={BACK}>
      <Spinner label="Loading account…" />
    </Screen>
  );
}

/**
 * The screen appears once, with everything the server has for it, so nothing
 * moves in after it is drawn. A part that failed, or that waits for a server
 * out of reach, says so in its place; Sign out is always there once it's drawn.
 */
function AccountScreen({ api, server }: { api: ApiClient; server: string }) {
  const me = useMe(api);
  const sessions = useDeviceSessions(api);
  const isAdmin = me.data?.role === "admin";
  const invites = useInvites(api, isAdmin);
  const { signOut } = useAuth();
  // Once drawn, the screen stays: a member made admin meanwhile doesn't blank it.
  const [drawn, setDrawn] = useState(false);
  if (!drawn) {
    if (onItsWay(me) || onItsWay(sessions) || (isAdmin && onItsWay(invites))) {
      return <AccountLoading />;
    }
    setDrawn(true);
  }
  return (
    <Screen title="Account" back={BACK}>
      <ServerCard server={server} />
      {me.data === undefined ? (
        <Notice tone="error">{missingMessage(me.error)}</Notice>
      ) : (
        <View className="gap-0.5">
          {me.data.display_name && me.data.display_name !== me.data.email ? (
            <Text className="font-medium">{me.data.display_name}</Text>
          ) : null}
          <Text className="text-muted-foreground break-words text-sm">
            {me.data.email} · {me.data.role === "admin" ? "Administrator" : "Member"}
          </Text>
        </View>
      )}
      <Notifications api={api} />
      <Devices api={api} />
      {me.data?.role === "admin" ? <Admin api={api} ownEmail={me.data.email} /> : null}
      <View className="border-border mb-8 flex-row flex-wrap items-center gap-3 border-t pt-4">
        <Button variant="outline" onPress={() => void signOut()}>
          <Text>Sign out</Text>
        </Button>
        <DeleteAccount api={api} />
      </View>
    </Screen>
  );
}

/** A request still being made. One paused until the server is back doesn't count. */
function onItsWay(query: Pick<UseQueryResult, "isPending" | "fetchStatus">): boolean {
  return query.isPending && query.fetchStatus === "fetching";
}

/** Why a part has no data: its error, or, with none, a request paused until the server is back. */
function missingMessage(error: Error | null): string {
  return messageFor(error ?? new OfflineError());
}

function Notifications({ api }: { api: ApiClient }) {
  const status = useQuery({ ...pushStatusQuery(api), enabled: false });
  const {
    mutate: sendTestPush,
    isPending: sending,
    data: sent,
    error: sendError,
  } = useTestPush(api);
  return (
    <Section title="Notifications">
      {PUSH_SUPPORTED ? (
        <Text className="text-muted-foreground">
          {status.data === "on"
            ? "This device gets notifications."
            : status.data === "denied"
              ? "Notifications are off for Teimerr in this device’s settings."
              : "This device can’t get notifications (a development build with push set up is needed)."}
        </Text>
      ) : (
        <Text className="text-muted-foreground">
          Send a test to phones with notifications enabled.
        </Text>
      )}
      <View className="flex-row flex-wrap gap-3">
        <Button
          variant="outline"
          loading={sending && "Sending…"}
          onPress={() => sendTestPush()}
        >
          <Text>Send a test notification</Text>
        </Button>
        {status.data === "denied" ? (
          <Button variant="ghost" onPress={() => void Linking.openSettings()}>
            <Text>Open settings</Text>
          </Button>
        ) : null}
      </View>
      {sent !== undefined ? (
        <Notice>
          {sent.devices === 1
            ? "Test notification queued for 1 device."
            : `Test notification queued for ${sent.devices} devices.`}
        </Notice>
      ) : null}
      {sendError !== null ? (
        <Notice tone="error">{messageFor(sendError)}</Notice>
      ) : null}
    </Section>
  );
}

function Devices({ api }: { api: ApiClient }) {
  const sessions = useDeviceSessions(api);
  const {
    mutate: revoke,
    isPending: revoking,
    error: revokeError,
  } = useRevokeSession(api);
  return (
    <Section title="Signed-in devices">
      {sessions.data === undefined ? (
        <Notice tone="error">{missingMessage(sessions.error)}</Notice>
      ) : (
        <SettingsList label="Signed-in devices">
          {sessions.data.map((device) => (
            <SettingsRow
              key={device.id}
              title={device.device_name ?? clientName(device.client)}
              detail={
                device.current
                  ? "This device"
                  : `Last used ${formatDate(device.last_used_at)}`
              }
              action={
                device.current ? null : (
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={revoking}
                    aria-label={`Sign out ${device.device_name ?? clientName(device.client)}`}
                    onPress={() => revoke(device.id)}
                  >
                    <Text>Sign out</Text>
                  </Button>
                )
              }
            />
          ))}
        </SettingsList>
      )}
      {revokeError !== null ? (
        <Notice tone="error">{messageFor(revokeError)}</Notice>
      ) : null}
    </Section>
  );
}

function clientName(client: "ios" | "android" | "web"): string {
  return {
    ios: "iPhone or iPad",
    android: "Android device",
    web: "Web browser",
  }[client];
}

function Admin({ api, ownEmail }: { api: ApiClient; ownEmail: string }) {
  const setupLink = useSetupLink(api);
  const { mutate: openSetup } = setupLink;
  const changeProvider = () =>
    openSetup(undefined, {
      onSuccess: ({ url }) => {
        if (Platform.OS === "web") {
          router.push({
            pathname: "/setup",
            params: { code: decodeQuery(url)["code"] ?? "" },
          });
        } else {
          void WebBrowser.openBrowserAsync(url);
        }
      },
    });

  return (
    <>
      <InvitedUsers api={api} ownEmail={ownEmail} />
      <Section title="Login provider">
        <Text className="text-muted-foreground">
          Change how people sign in to this server. The new provider is saved
          only after you sign in with it.
        </Text>
        <Button
          variant="outline"
          className="self-start"
          loading={setupLink.isPending && "Opening setup…"}
          onPress={changeProvider}
        >
          <Text>Change login provider</Text>
        </Button>
        {setupLink.error !== null ? (
          <Notice tone="error">{messageFor(setupLink.error)}</Notice>
        ) : null}
      </Section>
    </>
  );
}

function InvitedUsers({ api, ownEmail }: { api: ApiClient; ownEmail: string }) {
  const invites = useInvites(api, true);
  const { mutate: revoke, isPending: revoking, error: revokeError } = useRevokeInvite(api);
  const [now, setNow] = useState(Date.now);
  const currentTime = Math.max(now, invites.dataUpdatedAt);
  // Older links can have no designated recipient.
  const people = invites.data?.filter(
    (invite): invite is typeof invite & { email: string } =>
      invite.email !== null && (invite.used_at !== null || Date.parse(invite.expires_at) > currentTime),
  ) ?? [];
  const nextExpiry = people.reduce(
    (earliest, invite) => invite.used_at === null ? Math.min(earliest, Date.parse(invite.expires_at)) : earliest,
    Infinity,
  );

  useEffect(() => {
    if (nextExpiry === Infinity) return;
    const timer = setTimeout(() => setNow(Date.now()), Math.max(0, nextExpiry - Date.now()));
    return () => clearTimeout(timer);
  }, [nextExpiry]);

  return (
    <Section title="Invites">
      <Text className="text-muted-foreground">
        Invite someone to create an account with a one-time link.
      </Text>
      <CreateInviteDialog api={api} ownEmail={ownEmail} />
      {invites.error !== null || (invites.data === undefined && !onItsWay(invites)) ? (
        <Notice tone="error">{missingMessage(invites.error)}</Notice>
      ) : null}
      {people.length > 0 ? (
        <SettingsList label="Invited users">
          {people.map((invite) => {
            const acceptedAt = invite.used_at;
            const detail = acceptedAt !== null
              ? `Accepted ${formatDate(acceptedAt)}`
              : `Pending until ${formatDate(invite.expires_at)}`;
            return (
              <SettingsRow
                key={invite.id}
                title={invite.email}
                detail={detail}
                action={acceptedAt === null ? (
                  <Button
                    variant="danger"
                    size="sm"
                    disabled={revoking}
                    aria-label={`Revoke the invite for ${invite.email}`}
                    onPress={() => revoke(invite.id)}
                  >
                    <Text>Revoke</Text>
                  </Button>
                ) : null}
              />
            );
          })}
        </SettingsList>
      ) : null}
      {revokeError !== null ? <Notice tone="error">{messageFor(revokeError)}</Notice> : null}
    </Section>
  );
}

function SettingsList({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <View
      role="list"
      aria-label={label}
      className="gap-px overflow-hidden rounded-[20px]"
    >
      {children}
    </View>
  );
}

function SettingsRow({
  title,
  detail,
  action,
}: {
  title: string;
  detail: string;
  action: ReactNode;
}) {
  return (
    <View
      role="listitem"
      className="bg-card min-h-14 flex-row items-center gap-2 px-4 py-3"
    >
      <View className="min-w-0 flex-1">
        <Text className="break-words">{title}</Text>
        <Text className="text-muted-foreground text-sm">{detail}</Text>
      </View>
      {action}
    </View>
  );
}

function DeleteAccount({ api }: { api: ApiClient }) {
  const {
    mutate: deleteAccount,
    isPending: deleting,
    error: deleteError,
  } = useDeleteAccount(api);
  const { signOut } = useAuth();
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant="danger">
          <Text>Delete account</Text>
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete your account?</AlertDialogTitle>
          <AlertDialogDescription>
            Your tasks and everything else in the account are deleted, on every
            device. This can’t be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {deleteError !== null ? (
          <Notice tone="error">{messageFor(deleteError)}</Notice>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel>
            <Text>Cancel</Text>
          </AlertDialogCancel>
          <AlertDialogAction
            disabled={deleting}
            onPress={() =>
              deleteAccount(undefined, { onSuccess: () => void signOut() })
            }
          >
            <Text>Delete account</Text>
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
