# Testing on an Android phone

How to run Teimerr on a real Android phone against a server on your computer, sign in, and receive a push notification. You need no store account: Android development builds install directly, and Firebase Cloud Messaging (FCM) needs only a free Firebase project.

You need what [CONTRIBUTING.md](../CONTRIBUTING.md) lists, an Android phone with a USB cable, and either Android Studio (for `expo run:android`) or an [Expo account](https://expo.dev/signup) (for a build on EAS). Expo Go doesn't work: it returns to `exp://` after sign-in, which the server doesn't redirect to, and it has neither MMKV nor push.

## 1. Developer options and USB debugging

1. On the phone, open **Settings → About phone** and tap **Build number** seven times.
2. In **Settings → System → Developer options**, turn on **USB debugging**.
3. Connect the phone and accept the prompt to allow your computer. `adb devices` lists it as `device`.

## 2. Firebase, for push

1. In the [Firebase console](https://console.firebase.google.com/), create a project (Analytics can stay off).
2. Add an Android app with the package name `app.teimerr`. Download its `google-services.json` and keep it outside the repository, for example in `~/teimerr-dev/`.
3. In **Project settings → Service accounts**, choose **Generate new private key**. This is the FCM V1 key, a JSON file; keep it outside the repository too.

## 3. An Expo project, for push tokens

Push tokens belong to an Expo project. Use one of your own:

1. Create a project on [expo.dev](https://expo.dev) and copy its ID (a UUID, under **Project settings**).
2. In the project's **Credentials → Android**, add an application identifier `app.teimerr` and upload the FCM V1 key from step 2 under **FCM V1 service account key**.

Then, in the terminal you build from:

```sh
export EAS_PROJECT_ID=<the project's ID>
export GOOGLE_SERVICES_JSON=~/teimerr-dev/google-services.json
```

`apps/app/app.config.ts` reads both; nothing is committed.

## 4. Build and install the development build

Either build on your computer, with Android Studio's SDK and the phone connected:

```sh
pnpm --filter @teimerr/app exec expo run:android --device
```

or build on EAS and install the APK it links to (open the link on the phone):

```sh
pnpm --filter @teimerr/app exec eas build --profile development --platform android
```

Then start Metro, which serves the app's JavaScript to the build: `pnpm --filter @teimerr/app start`.

## 5. A server the phone can reach

Run the server as [docs/configuration.md](configuration.md) describes, with the web app built and the worker running, which sends the push:

```sh
pnpm --filter @teimerr/app web:export
export WEB_APP_DIR=$PWD/apps/app/dist
uv run teimerr migrate
LOG_FORMAT=console uv run teimerr web      # prints a setup code on first start
LOG_FORMAT=console uv run teimerr worker   # in a second terminal
```

The phone reaches it one of two ways:

- **USB:** `adb reverse tcp:8000 tcp:8000`. The phone's `localhost:8000` is now your computer's, so keep `BASE_URL` at its default, `http://localhost:8000`.
- **Wi-Fi:** an https tunnel to port 8000, for example `cloudflared tunnel --url http://localhost:8000`. Set `BASE_URL` to the tunnel's `https://` address and restart `teimerr web`.

## 6. Set the server up

1. In Google Cloud, create an OAuth client of type **Web application** with the redirect URI `BASE_URL/oauth/callback/google`, for example `http://localhost:8000/oauth/callback/google`.
2. Open `BASE_URL/setup` in your computer's browser, enter the setup code from the log, then the client ID and secret, and sign in with Google. You are now the server's admin, signed in to the web app.

## 7. Sign in on the phone

1. Open Teimerr on the phone and tap **Use a self-hosted server**.
2. Enter the server's address with its scheme: `http://localhost:8000` over USB, or the tunnel's address.
3. Tap **Continue with Google** and sign in with the same Google account. Google's page opens in a sheet over the app and closes by itself.
4. Allow notifications when the app asks.

## 8. Send a test push

In the web app on your computer, open **Account** and tap **Send a test notification**. It answers "Sent to 1 device", and the notification arrives on the phone within a few seconds. The phone's **Account** screen shows "This device gets notifications."

If nothing arrives, check in order: the worker is running; the phone's Account screen says it gets notifications; the Expo project's ID matches `EAS_PROJECT_ID`; and the FCM V1 key is uploaded to that project.
