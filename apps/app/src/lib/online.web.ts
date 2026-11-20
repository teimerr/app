/** Browsers report online, offline and focus themselves; TanStack Query listens by default. */
export function watchConnectivity(): () => void {
  return () => undefined;
}
