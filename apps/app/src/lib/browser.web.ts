/** The browser behind the web app. browser.ts has the phones' version and the details. */

export function webServer(): string {
  return window.location.origin;
}

export function isReturningFromSignIn(): boolean {
  return window.location.pathname === '/auth';
}

export function leaveFor(url: string): void {
  window.location.assign(url);
}

export const tabStorage = {
  get: (key: string): string | null => {
    try {
      return sessionStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set: (key: string, value: string): void => {
    try {
      sessionStorage.setItem(key, value);
    } catch {
      // Storage is off: the step is lost on a reload, nothing worse.
    }
  },
  remove: (key: string): void => {
    try {
      sessionStorage.removeItem(key);
    } catch {
      // Nothing to forget.
    }
  },
};

/**
 * Web Locks run each tab's work under `name` one after another. Without
 * them (old browsers), the work runs at once; refreshing retries a lost race.
 */
export function oneTabAtATime<T>(name: string, work: () => Promise<T>): Promise<T> {
  const locks = typeof navigator === 'undefined' ? undefined : navigator.locks;
  return locks === undefined ? work() : locks.request(name, work);
}
