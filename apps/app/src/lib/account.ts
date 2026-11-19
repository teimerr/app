import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { unwrap, type ApiClient } from './api';
import { KEYS } from './keys';

/** The account, its devices, and for admins its invites. */

export function useMe(api: ApiClient) {
  return useQuery({ queryKey: KEYS.me, queryFn: () => unwrap(api.GET('/api/v1/me')) });
}

export function useDeviceSessions(api: ApiClient) {
  return useQuery({ queryKey: KEYS.sessions, queryFn: () => unwrap(api.GET('/api/v1/me/sessions')) });
}

export function useRevokeSession(api: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.DELETE('/api/v1/me/sessions/{session_id}', { params: { path: { session_id: id } } })),
    onSettled: () => queryClient.invalidateQueries({ queryKey: KEYS.sessions }),
    networkMode: 'always',
  });
}

export function useTestPush(api: ApiClient) {
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/me/test-push')),
    networkMode: 'always',
  });
}

export function useDeleteAccount(api: ApiClient) {
  return useMutation({ mutationFn: () => unwrap(api.DELETE('/api/v1/me')), networkMode: 'always' });
}

export function useInvites(api: ApiClient, enabled: boolean) {
  return useQuery({
    queryKey: KEYS.invites,
    queryFn: () => unwrap(api.GET('/api/v1/admin/invites')),
    enabled,
  });
}

export function useCreateInvite(api: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (email: string | null) =>
      unwrap(api.POST('/api/v1/admin/invites', { body: { email } })),
    onSettled: () => queryClient.invalidateQueries({ queryKey: KEYS.invites }),
    networkMode: 'always',
  });
}

export function useRevokeInvite(api: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.DELETE('/api/v1/admin/invites/{invite_id}', { params: { path: { invite_id: id } } })),
    onSettled: () => queryClient.invalidateQueries({ queryKey: KEYS.invites }),
    networkMode: 'always',
  });
}

export function useSetupLink(api: ApiClient) {
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/admin/setup-link')),
    networkMode: 'always',
  });
}
