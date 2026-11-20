const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });

/** A date as the device's locale writes it, such as "19 Nov 2026". */
export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso));
}

/** A server's address as people say it: without https://. */
export function serverName(server: string): string {
  return server.replace(/^https:\/\//, '');
}
