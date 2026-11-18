# 0012. The app owns a Teimerr calendar in Google

- Status: accepted
- Date: 2026-11-18

## Context

Phase 2 connects Google Calendar and places each user's open tasks into it. One open question was what to do with the app's events when a user disconnects: delete them or leave them. Once access is removed on Google's side, the app can't change anything there anyway. In 007, labels are created in the Google Calendar UI and the app only reads them.

## Decision

On connect, the server creates a secondary calendar named "Teimerr" in the user's Google account (`calendars.insert`, in the user's timezone), with one event label for each of the user's labels. All of the app's writes go to that calendar.

- The app owns the labels. Changes made in the app update the calendar's label set; edits made in Google are overwritten on the next sync.
- If the sync finds the calendar deleted (HTTP 404), it recreates it with its labels and every current placement within one poll interval.
- A working connection is part of being set up. Whenever a user has none (never connected, disconnected in the app, access removed in Google, or a failed token refresh), the app goes to the connect screen and its Google OAuth flow. "Disconnect" revokes the connection and opens that flow, which is also how a user switches Google accounts.
- Nothing is cleaned up on disconnect. The user removes everything the app wrote by deleting the one calendar. Reconnecting the same account reuses the calendar if it still exists.

## Consequences

- The write scope narrows to `calendar.app.created`, so Teimerr can't write to the user's other calendars. Reading busy time needs `calendar.calendarlist.readonly` and `calendar.events.readonly`; the PR confirms the minimum.
- These are Google's sensitive scopes, not restricted ones. The hosted version needs Google's app verification but no CASA security assessment, unlike Gmail's restricted scopes, which need a yearly one beyond 100 users ([Google](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification)). Self-hosters use their own Google Cloud project.
- First thing to check in the PR: whether the API accepts label writes on a calendar created with `calendar.app.created`. If it doesn't, events fall back to Google's 11 `colorId` colours, picked from each label's colour.
- Events a user adds to the Teimerr calendar by hand lack the app's marker and count as busy.
- Still open: a user with no Google account, such as an Apple sign-in user who keeps their calendar in iCloud, can't get past the connect screen. Either they may skip it and use tasks without planning, or they wait for another calendar provider.
