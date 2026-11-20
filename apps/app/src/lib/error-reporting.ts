import * as Sentry from '@sentry/react-native';

// Closing the SDK flushes events and shuts down its shared native client.
// Finish that work before opening a client for another server.
let closing: Promise<void> = Promise.resolve();
let generation = 0;
let reporting = false;

export function reportErrorsFor(dsn: string, environment: string | null | undefined): void {
  reporting = true;
  const started = ++generation;
  void closing.then(() => {
    if (started !== generation) return;
    Sentry.init({
      dsn,
      ...(environment == null ? {} : { environment }),
      sendDefaultPii: false,
      maxBreadcrumbs: 0,
      beforeBreadcrumb: () => null,
      attachScreenshot: false,
      attachViewHierarchy: false,
      beforeSend: (event) => {
        if (started !== generation) return null;
        delete event.request;
        delete event.user;
        return event;
      },
    });
  });
}

export function stopReportingErrors(): void {
  if (!reporting) return;
  reporting = false;
  generation += 1;
  closing = closing.then(() => Sentry.close());
}

export const withErrorBoundary = Sentry.wrap;
