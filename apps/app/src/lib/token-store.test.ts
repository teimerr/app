import * as SecureStore from 'expo-secure-store';
import { beforeEach, expect, it, vi } from 'vitest';

import { clearSession, loadSession, saveSession } from './token-store';

vi.mock('expo-crypto', () => ({ randomUUID: () => 'migrated-session' }));
vi.mock('expo-secure-store', () => ({
  AFTER_FIRST_UNLOCK: 0,
  getItemAsync: vi.fn(),
  setItemAsync: vi.fn(),
  deleteItemAsync: vi.fn(),
}));

let stored: string | null;
beforeEach(() => {
  stored = null;
  vi.mocked(SecureStore.getItemAsync).mockImplementation(async () => stored);
  vi.mocked(SecureStore.setItemAsync).mockImplementation(async (_key, value) => {
    stored = value;
  });
  vi.mocked(SecureStore.deleteItemAsync).mockImplementation(async () => {
    stored = null;
  });
});

it('gives an existing phone login a stable ID', async () => {
  stored = JSON.stringify({ server: 'https://example.com', refreshToken: 'refresh' });

  const loaded = await loadSession();
  expect(loaded).toEqual({
    id: 'migrated-session',
    server: 'https://example.com',
    refreshToken: 'refresh',
  });
  expect(await loadSession()).toEqual(loaded);
});

it('clears credentials after any write already queued by refresh', async () => {
  const session = { id: 'first', server: 'https://example.com', refreshToken: 'refresh' };
  const write = saveSession(session);
  const clear = clearSession(session.id);

  await Promise.all([write, clear]);
  expect(await loadSession()).toBeNull();
});

it('keeps the replacement login when the old session is cleared', async () => {
  const next = { id: 'second', server: 'https://example.com', refreshToken: 'refresh' };
  await saveSession(next);
  await clearSession('first');

  expect(await loadSession()).toEqual(next);
});
