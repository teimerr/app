import { createApiClient } from '@teimerr/api-client';
import {
  checkCompatibility,
  InvalidServerUrlError,
  knownLoginMethods,
  normalizeServerUrl,
  type LoginMethod,
} from '@teimerr/core';
import { queryOptions, useQuery } from '@tanstack/react-query';
import Constants from 'expo-constants';
import { Platform } from 'react-native';

import type { ServerInfo } from './api';

/** This app's version, which servers compare with their `min_app_version`. */
export const APP_VERSION = Constants.expoConfig?.version ?? '0.0.0';

const TIMEOUT_MS = 10_000;

/** What the sign-in screen needs to know about a server, or why it can't use it. */
export type ServerCheck =
  | { ok: true; server: string; info: ServerInfo; methods: LoginMethod[] }
  | { ok: false; problem: string };

/** The web app belongs to the server that serves it. */
export function webServer(): string {
  return typeof window === 'undefined' ? '' : window.location.origin;
}

/** GET /api/server-info, or a problem a person can act on. */
export async function checkServer(server: string): Promise<ServerCheck> {
  let answer: ServerInfo | 'unavailable' | 'not-teimerr';
  try {
    answer = await fetchServerInfo(server);
  } catch {
    return { ok: false, problem: 'No Teimerr server answered there. Check the address and the connection.' };
  }
  if (answer === 'unavailable') {
    return { ok: false, problem: 'The server isn’t working right now. Try again shortly.' };
  }
  if (answer === 'not-teimerr') {
    return { ok: false, problem: 'That address answers, but it isn’t a Teimerr server.' };
  }
  const info = answer;
  const compatibility = checkCompatibility(info, APP_VERSION);
  if (!compatibility.ok) {
    return {
      ok: false,
      problem:
        compatibility.problem === 'app-too-old'
          ? `This server needs a newer app (version ${info.min_app_version} or later). Update Teimerr${Platform.OS === 'web' ? ' by reloading the page' : ''}.`
          : 'This server runs a version of Teimerr that this app can’t talk to.',
    };
  }
  const methods = knownLoginMethods(info.login_methods);
  if (methods.length === 0) {
    return {
      ok: false,
      problem: `This server isn’t set up yet. Its admin finishes setup at ${server}/setup.`,
    };
  }
  return { ok: true, server, info, methods };
}

/** Normalize what someone typed, then check that server. */
export async function checkTypedServer(typed: string): Promise<ServerCheck> {
  let server: string;
  try {
    server = normalizeServerUrl(typed);
  } catch (error) {
    if (error instanceof InvalidServerUrlError) {
      return { ok: false, problem: 'That isn’t a server address. Enter one like tasks.example.org.' };
    }
    throw error;
  }
  return checkServer(server);
}

/** server-info, or what else answered. Throws when nothing answers. */
async function fetchServerInfo(server: string): Promise<ServerInfo | 'unavailable' | 'not-teimerr'> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), TIMEOUT_MS);
  try {
    const client = createApiClient({ baseUrl: server });
    const { data, response } = await client.GET('/api/server-info', { signal: abort.signal });
    if (response.status >= 500) return 'unavailable';
    return response.ok && isServerInfo(data) ? data : 'not-teimerr';
  } finally {
    clearTimeout(timer);
  }
}

function isServerInfo(data: unknown): data is ServerInfo {
  if (typeof data !== 'object' || data === null) return false;
  const fields = data as Record<string, unknown>;
  return (
    Array.isArray(fields['api_versions']) &&
    Array.isArray(fields['login_methods']) &&
    typeof fields['min_app_version'] === 'string'
  );
}

/**
 * A server's check as a query: kept a few minutes when the server is usable,
 * asked again at once when it wasn't. Not kept on the device, since a
 * server's answer can change while the app is closed.
 */
export function serverCheckQuery(server: string) {
  return queryOptions({
    queryKey: ['server-check', server],
    queryFn: () => checkServer(server),
    staleTime: (query) => (query.state.data?.ok === true ? 5 * 60_000 : 0),
    meta: { persist: false },
  });
}

export function useServerCheck(server: string | null) {
  return useQuery({ ...serverCheckQuery(server ?? ''), enabled: server !== null && server !== '' });
}
