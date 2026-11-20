import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { createParser } from 'eventsource-parser';
import { fetch as streamingFetch } from 'expo/fetch';
import { useEffect, useState } from 'react';
import { AppState, Platform } from 'react-native';

import { SignedOutError } from './errors';
import type { Session } from './session';
import { KEYS, SERVER_DATA } from './keys';

/**
 * Live updates: the server's event stream (`GET /api/v1/events`, decision
 * 0024) tells the app what changed, and the app refetches it. Events carry
 * IDs only.
 *
 * - `ready` opens the stream: refetch everything on screen, since changes
 *   while disconnected aren't sent again.
 * - `changed` names a kind of thing and its ID: refetch what shows it.
 * - A `heartbeat` comes every 25 s; a minute of silence means the stream died.
 *
 * The stream is read with streaming fetch (expo/fetch on phones, the
 * browser's fetch on the web) on every platform. It reconnects with backoff;
 * a 401 refreshes the token first, and a refused refresh means the session
 * ended, which signs the app out. Phones close it while the app is in the
 * background and reopen it, with a refetch, when it returns.
 */
const SILENCE_MS = 60_000;
const BACKOFF_FIRST_MS = 1_000;
const BACKOFF_MAX_MS = 30_000;

type LiveEvent =
  | { type: 'ready' }
  | { type: 'heartbeat' }
  | { type: 'changed'; resource: string; id: string };

export function useLiveUpdates(session: Session | null): void {
  const queryClient = useQueryClient();
  const active = useAppActive();
  useEffect(() => {
    if (session === null || !active) return undefined;
    return follow(session, (event) => apply(queryClient, event));
  }, [session, active, queryClient]);
}

function apply(queryClient: QueryClient, event: LiveEvent): void {
  switch (event.type) {
    case 'ready':
      // What the server holds; not the app's own state, such as push registration.
      for (const queryKey of SERVER_DATA) void queryClient.invalidateQueries({ queryKey });
      return;
    case 'changed':
      if (event.resource === 'task') void queryClient.invalidateQueries({ queryKey: KEYS.tasks });
      if (event.resource === 'session') void queryClient.invalidateQueries({ queryKey: KEYS.sessions });
      return;
    case 'heartbeat':
      return;
  }
}

/** Follow the session's events until the returned function is called. */
function follow(session: Session, onEvent: (event: LiveEvent) => void): () => void {
  let stopped = false;
  let current: AbortController | null = null;
  let failures = 0;

  const run = async () => {
    while (!stopped) {
      current = new AbortController();
      const opened = await readOnce(session, current, (event) => {
        if (event.type === 'ready') failures = 0;
        onEvent(event);
      }).catch((error: unknown) => (error instanceof SignedOutError ? 'signed-out' : 'failed'));
      if (stopped || opened === 'signed-out') return;
      // A token that just expired is refreshed and the stream reopened at
      // once; a stream that keeps refusing fresh tokens waits like any failure.
      if (opened === 'refreshed' && failures === 0) {
        failures = 1;
        continue;
      }
      const delay = Math.min(BACKOFF_FIRST_MS * 2 ** failures, BACKOFF_MAX_MS);
      failures += 1;
      await new Promise((resolve) => setTimeout(resolve, delay * (0.5 + Math.random() / 2)));
    }
  };
  void run();
  return () => {
    stopped = true;
    current?.abort();
  };
}

/** One connection, until it ends. 'refreshed' when the token was refused and is now new. */
async function readOnce(
  session: Session,
  abort: AbortController,
  onEvent: (event: LiveEvent) => void,
): Promise<'ended' | 'refreshed'> {
  const response = await streamingFetch(`${session.server}/api/v1/events`, {
    headers: {
      Authorization: `Bearer ${await session.accessToken()}`,
      Accept: 'text/event-stream',
    },
    signal: abort.signal,
  });
  if (response.status === 401) {
    await session.refresh();
    return 'refreshed';
  }
  if (!response.ok || response.body === null) throw new Error(`events: ${response.status}`);

  let silence: ReturnType<typeof setTimeout> | undefined;
  const heard = () => {
    clearTimeout(silence);
    silence = setTimeout(() => abort.abort(), SILENCE_MS);
  };
  const parser = createParser({
    onEvent: (message) => {
      heard();
      const event = parseEvent(message.data);
      if (event !== null) onEvent(event);
    },
  });
  heard();
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return 'ended';
      parser.feed(decoder.decode(value, { stream: true }));
    }
  } finally {
    clearTimeout(silence);
  }
}

function parseEvent(data: string): LiveEvent | null {
  try {
    const event: unknown = JSON.parse(data);
    if (typeof event !== 'object' || event === null) return null;
    const fields = event as Record<string, unknown>;
    if (fields['type'] === 'ready' || fields['type'] === 'heartbeat') {
      return { type: fields['type'] };
    }
    if (
      fields['type'] === 'changed' &&
      typeof fields['resource'] === 'string' &&
      typeof fields['id'] === 'string'
    ) {
      return { type: 'changed', resource: fields['resource'], id: fields['id'] };
    }
  } catch {
    // A newer server's event this app can't read.
  }
  return null;
}

/** Whether the app is in front. Always true on the web, where the tab keeps its stream. */
function useAppActive(): boolean {
  const [active, setActive] = useState(Platform.OS === 'web' || AppState.currentState === 'active');
  useEffect(() => {
    if (Platform.OS === 'web') return undefined;
    const subscription = AppState.addEventListener('change', (status) => {
      setActive(status === 'active');
    });
    return () => subscription.remove();
  }, []);
  return active;
}
