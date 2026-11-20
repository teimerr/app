/** Query keys, so screens and live updates name the same data. */
export const KEYS = {
  tasks: ['tasks'],
  me: ['me'],
  sessions: ['sessions'],
  invites: ['invites'],
  pushStatus: ['push-status'],
} as const;

/** The server's data, which the app refetches whenever its event stream opens. */
export const SERVER_DATA = [KEYS.tasks, KEYS.me, KEYS.sessions, KEYS.invites] as const;
