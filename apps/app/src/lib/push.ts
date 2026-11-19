import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { unwrap, type ApiClient } from './api';

/**
 * Push notifications on phones (the server side is decision 0025). After
 * sign-in, and on every start since a token can change, the app asks for
 * permission, gets its Expo push token and registers it for this session.
 * Notifications carry at most a task title and an ID.
 *
 * Expo Go can't do this: it needs a development build with the Expo project's
 * ID (`extra.eas.projectId`, set by `eas init`) and, on iOS, an APNs key.
 */
export type PushStatus = 'on' | 'denied' | 'unavailable';

Notifications.setNotificationHandler({
  handleNotification: () =>
    Promise.resolve({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: false,
      shouldSetBadge: false,
    }),
});

function projectId(): string | undefined {
  const extra = Constants.expoConfig?.extra as { eas?: { projectId?: string } } | undefined;
  return extra?.eas?.projectId ?? Constants.easConfig?.projectId;
}

export async function registerForPush(api: ApiClient): Promise<PushStatus> {
  const id = projectId();
  if (!Device.isDevice || id === undefined) return 'unavailable';
  if (Platform.OS === 'android') {
    // Android shows the permission prompt only once a channel exists.
    await Notifications.setNotificationChannelAsync('default', {
      name: 'Notifications',
      importance: Notifications.AndroidImportance.DEFAULT,
    });
  }
  let permission = await Notifications.getPermissionsAsync();
  if (!permission.granted && permission.canAskAgain) {
    permission = await Notifications.requestPermissionsAsync();
  }
  if (!permission.granted) return 'denied';
  const { data: token } = await Notifications.getExpoPushTokenAsync({ projectId: id });
  await unwrap(api.PUT('/api/v1/me/push-token', { body: { token } }));
  return 'on';
}

/** Whether this platform can receive notifications at all. */
export const PUSH_SUPPORTED = true;
