import * as Sentry from '@sentry/react-native';
import { expect, it, vi } from 'vitest';

import { reportErrorsFor, stopReportingErrors } from './error-reporting';

vi.mock('@sentry/react-native', () => ({
  init: vi.fn(),
  close: vi.fn(),
  wrap: vi.fn(),
}));

it('stops sending to the old destination and waits for it to close before opening another', async () => {
  reportErrorsFor('https://first.example.com', 'test');
  await vi.waitFor(() => expect(Sentry.init).toHaveBeenCalledTimes(1));
  const old = vi.mocked(Sentry.init).mock.calls[0]?.[0];
  const event = { type: undefined, message: 'test' };
  expect(old?.beforeSend?.(event, {})).toEqual(event);

  let finishClosing = () => {};
  vi.mocked(Sentry.close).mockReturnValueOnce(new Promise<void>((resolve) => {
    finishClosing = resolve;
  }));
  stopReportingErrors();
  expect(old?.beforeSend?.(event, {})).toBeNull();

  reportErrorsFor('https://second.example.com', null);
  await vi.waitFor(() => expect(Sentry.close).toHaveBeenCalledTimes(1));
  expect(Sentry.init).toHaveBeenCalledTimes(1);
  finishClosing();
  await vi.waitFor(() => expect(Sentry.init).toHaveBeenCalledTimes(2));
  expect(Sentry.init).toHaveBeenLastCalledWith(expect.objectContaining({
    dsn: 'https://second.example.com',
  }));
});
