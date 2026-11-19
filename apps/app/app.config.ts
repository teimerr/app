// app.json holds the app's config; this adds what differs per builder.
//
// - EAS_PROJECT_ID: the Expo project that push tokens belong to. Until the
//   project's own ID is committed (`eas init`), and for contributors who test
//   push with an Expo project of their own (docs/testing-on-android.md).
// - GOOGLE_SERVICES_JSON: the path to a Firebase project's google-services.json,
//   which Android needs for push (FCM). Never committed.
import type { ConfigContext, ExpoConfig } from 'expo/config';

type Extra = { eas?: { projectId?: string } } & Record<string, unknown>;

export default ({ config }: ConfigContext): ExpoConfig => {
  const extra = (config.extra ?? {}) as Extra;
  const projectId = process.env['EAS_PROJECT_ID'] ?? extra.eas?.projectId;
  const googleServicesFile = process.env['GOOGLE_SERVICES_JSON'] ?? config.android?.googleServicesFile;
  return {
    ...config,
    name: config.name ?? 'Teimerr',
    slug: config.slug ?? 'teimerr',
    android: {
      ...config.android,
      ...(googleServicesFile === undefined ? {} : { googleServicesFile }),
    },
    extra: { ...extra, ...(projectId === undefined ? {} : { eas: { ...extra.eas, projectId } }) },
  };
};
