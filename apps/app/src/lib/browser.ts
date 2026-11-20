/**
 * What the app needs from a browser, on phones: nothing, or a stand-in.
 * browser.web.ts is the web build's version. Shared code calls these instead
 * of window, navigator or the storages [ESLint], so phone code never touches
 * a browser global.
 */

/** The web app's server: the origin that serves it. Phones choose theirs. */
export function webServer(): string {
  return '';
}

/** Whether this page load is the return from a sign-in at /auth. */
export function isReturningFromSignIn(): boolean {
  return false;
}

/** Leave the app for a page, in the same tab. Phones open sheets instead. */
export function leaveFor(_url: string): void {
  throw new Error('Phones open the sign-in in a sheet, not by leaving the app');
}

const memory = new Map<string, string>();

/** Storage that lasts as long as the tab; on phones, as long as the app runs. */
export const tabStorage = {
  get: (key: string): string | null => memory.get(key) ?? null,
  set: (key: string, value: string): void => {
    memory.set(key, value);
  },
  remove: (key: string): void => {
    memory.delete(key);
  },
};

/** Run `work` while no other tab runs work under `name`. Phones have one app. */
export function oneTabAtATime<T>(_name: string, work: () => Promise<T>): Promise<T> {
  return work();
}
