import * as Sentry from '@sentry/react-native';

import type { ServerInfo } from './api';

/**
 * Crash reports go to whoever runs the server the app is signed in to, if
 * its server-info names an address, and nowhere otherwise (decision 0016).
 * Reports carry no task content: no breadcrumbs, screenshots, view
 * hierarchies or request data.
 */
let reportingTo: string | null = null;

export function reportErrorsFor(info: ServerInfo | undefined): void {
  const reporting = info?.app_error_reporting ?? null;
  if (reporting === null || reportingTo === reporting.sentry_dsn) return;
  if (reportingTo !== null) return; // One address per run; a new server's applies after a restart.
  reportingTo = reporting.sentry_dsn;
  Sentry.init({
    dsn: reporting.sentry_dsn,
    environment: reporting.environment,
    sendDefaultPii: false,
    maxBreadcrumbs: 0,
    beforeBreadcrumb: () => null,
    attachScreenshot: false,
    attachViewHierarchy: false,
    beforeSend: (event) => {
      delete event.request;
      delete event.user;
      return event;
    },
  });
}

export function stopReportingErrors(): void {
  if (reportingTo === null) return;
  reportingTo = null;
  void Sentry.close();
}

export const withErrorBoundary = Sentry.wrap;
