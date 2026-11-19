import { onlineManager } from '@tanstack/react-query';

/**
 * The server can be out of reach while the device is online: Wi-Fi without
 * internet, a captive portal, the server restarting. For the app that is the
 * same as being offline, so changes pause (and are kept with the cache)
 * instead of failing, and the screens say so. The app asks the server's
 * health check, with backoff, until it answers; the network coming back
 * resumes things too.
 */
const PROBE_FIRST_MS = 2_000;
const PROBE_MAX_MS = 30_000;

let probing = false;

export function serverUnreachable(server: string): void {
  onlineManager.setOnline(false);
  if (probing) return;
  probing = true;
  let delay = PROBE_FIRST_MS;
  const probe = async () => {
    try {
      const response = await fetch(`${server}/healthz`);
      if (response.ok) {
        probing = false;
        onlineManager.setOnline(true);
        return;
      }
    } catch {
      // Still out of reach.
    }
    delay = Math.min(delay * 2, PROBE_MAX_MS);
    setTimeout(() => void probe(), delay);
  };
  setTimeout(() => void probe(), delay);
}
