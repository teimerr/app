import { browserDeviceName } from '@teimerr/core';

/** The name this browser gets in the account's list of signed-in devices. */
export function deviceName(): string {
  return browserDeviceName(typeof navigator === 'undefined' ? '' : navigator.userAgent);
}
