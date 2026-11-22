import { expect, it, vi } from 'vitest';

import { SignedOutError } from './errors';
import { refreshTokens } from './oauth';
import { Session } from './session';
import { newSessionId } from './token-store';

vi.mock('react-native', () => ({ Platform: { OS: 'web' } }));
vi.mock('./browser', () => ({
  oneTabAtATime: (_name: string, work: () => Promise<unknown>) => work(),
}));
vi.mock('./oauth', () => ({ refreshTokens: vi.fn() }));
vi.mock('./error-reporting', () => ({ stopReportingErrors: vi.fn() }));
vi.mock('./reachability', () => ({ serverUnreachable: vi.fn() }));
vi.mock('./tasks', () => ({ registerTaskMutations: vi.fn() }));
vi.mock('./token-store', () => ({
  matchesSession: () => true,
  watchSession: () => () => undefined,
  clearSession: vi.fn().mockResolvedValue(undefined),
  newSessionId: vi.fn(),
}));
vi.mock('./storage', () => ({
  STORAGE_KEYS: { queryCache: 'query-cache' },
  storage: { getString: () => undefined, remove: vi.fn() },
}));

it.each(['other-session', null])('rejects a refresh with session ID %s', async (id) => {
  vi.mocked(refreshTokens).mockResolvedValue({
    accessToken: 'opaque-test-token',
    expiresIn: 900,
    refreshToken: undefined,
  });
  vi.mocked(newSessionId).mockReturnValue(id);
  const ended = vi.fn();
  const session = new Session({ id: 'current-session', server: 'https://example.com' }, ended);

  await expect(session.refresh()).rejects.toBeInstanceOf(SignedOutError);
  expect(ended).toHaveBeenCalledWith(session, true);
  await expect(session.accessToken()).rejects.toBeInstanceOf(SignedOutError);
});
