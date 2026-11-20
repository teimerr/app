import * as Device from 'expo-device';
import { Platform } from 'react-native';

/** The name this phone gets in the account's list of signed-in devices. */
export function deviceName(): string {
  return Device.deviceName ?? Device.modelName ?? (Platform.OS === 'ios' ? 'iPhone' : 'Android phone');
}
