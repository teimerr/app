/**
 * A message for the next screen, such as why a web sign-in failed when /auth
 * sends the person back. Kept in memory and read once, so it can't come from
 * a link: /sign-in?error=… would let anyone put words on the screen.
 */
type Screen = 'sign-in' | 'invite' | 'setup' | 'tasks';

const messages = new Map<Screen, string>();

export function setFlash(screen: Screen, message: string): void {
  messages.set(screen, message);
}

export function takeFlash(screen: Screen): string | null {
  const message = messages.get(screen) ?? null;
  messages.delete(screen);
  return message;
}
