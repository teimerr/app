import { useEffect, useState } from 'react';

/**
 * A message for the next screen, such as why a web sign-in failed when /auth
 * sends the person back. Kept in memory and shown once, so it can't come from
 * a link: /sign-in?error=… would let anyone put words on the screen.
 *
 * The screen reads it while rendering and forgets it only once it is on
 * screen: React may render a screen, throw that render away and render it
 * again, and a message removed by the first render would be lost.
 */
type Screen = 'sign-in' | 'invite' | 'setup';

const messages = new Map<Screen, string>();

export function setFlash(screen: Screen, message: string): void {
  messages.set(screen, message);
}

/** The message left for this screen, if any, shown once. */
export function useFlash(screen: Screen): string | null {
  const [message] = useState(() => messages.get(screen) ?? null);
  useEffect(() => {
    if (message !== null && messages.get(screen) === message) messages.delete(screen);
  }, [screen, message]);
  return message;
}
