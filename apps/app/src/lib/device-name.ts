import { browserDeviceName } from '@teimerr/core';
import * as Device from 'expo-device';
import { Platform } from 'react-native';

/** The name this device gets in the account's list of signed-in devices. */
export function deviceName(): string {
  if (Platform.OS === 'web') {
    return browserDeviceName(typeof navigator === 'undefined' ? '' : navigator.userAgent);
  }
  return Device.deviceName ?? Device.modelName ?? (Platform.OS === 'ios' ? 'iPhone' : 'Android phone');
}
