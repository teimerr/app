import { useRef, useState } from 'react';
import { Platform } from 'react-native';

import { CopyValue } from '@/components/copy-value';
import { Field } from '@/components/field';
import { Notice } from '@/components/notice';
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Text } from '@/components/ui/text';
import { useCreateInvite } from '@/lib/account';
import type { ApiClient } from '@/lib/api';
import { messageFor } from '@/lib/errors';

const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+$/;

/** `ownEmail` is the admin's: an invite can't be made out to it. */
export function CreateInviteDialog({ api, ownEmail }: { api: ApiClient; ownEmail: string }) {
  const create = useCreateInvite(api);
  const creating = useRef(false);
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState('');
  const [emailError, setEmailError] = useState<string | null>(null);
  // The link is shown only once, so the window stays open until it was copied
  // or shared. A copy that failed counts too: the person is told to select the
  // link instead, which the app can't see. Kept by link, so a copy of an
  // earlier link that finishes late doesn't count for the next one.
  const [takenLink, setTakenLink] = useState<string | null>(null);
  const address = email.trim();
  const mustTakeLink = create.data !== undefined && takenLink !== create.data.url;

  function submit() {
    if (creating.current || create.data !== undefined) return;
    if (!EMAIL_PATTERN.test(address)) {
      setEmailError(address === '' ? 'Enter an email address.' : 'Enter a valid email address.');
      return;
    }
    // The server refuses it too, also for addresses that differ only in Unicode case folding.
    if (address.toLowerCase() === ownEmail.toLowerCase()) {
      setEmailError('You can’t invite your own email address.');
      return;
    }
    setEmailError(null);
    creating.current = true;
    create.mutate(address, {
      onSettled: () => { creating.current = false; },
    });
  }

  function changeOpen(next: boolean) {
    // The server only returns the link when it creates the invite.
    if (!next && (creating.current || mustTakeLink)) return;
    setOpen(next);
    if (!next) {
      setEmail('');
      setEmailError(null);
      create.reset();
    }
  }

  return (
    <AlertDialog open={open} onOpenChange={changeOpen}>
      <AlertDialogTrigger asChild>
        <Button variant="outline" className="self-start">
          <Text>Create invite link</Text>
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent role="dialog" avoidKeyboard>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {create.data === undefined ? 'Create invite link' : 'Invite link created'}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {create.data === undefined
              ? 'The link works once, for the person who signs in with this email.'
              : `${Platform.OS === 'web' ? 'Copy' : 'Share'} the link before closing this window.`}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {create.data === undefined ? (
          <Field
            label="Email address"
            aria-required
            value={email}
            error={emailError}
            editable={!create.isPending}
            onChangeText={(value) => {
              setEmail(value);
              setEmailError(null);
              if (create.isError) create.reset();
            }}
            placeholder="ada@example.org"
            autoCapitalize="none"
            autoComplete="email"
            autoCorrect={false}
            maxLength={320}
            spellCheck={false}
            inputMode="email"
            keyboardType="email-address"
            onSubmitEditing={submit}
          />
        ) : (
          <CopyValue
            label="Invite link"
            hideLabel
            value={create.data.url}
            action={Platform.OS === 'web' ? 'Copy link' : 'Share link'}
            onResult={(result, link) => {
              if (result !== 'dismissed') setTakenLink(link);
            }}
          />
        )}
        {create.error !== null ? <Notice tone="error">{messageFor(create.error)}</Notice> : null}
        <AlertDialogFooter>
          <AlertDialogCancel
            variant={create.data === undefined ? 'ghost' : 'default'}
            disabled={create.isPending || mustTakeLink}
          >
            <Text>{create.data === undefined ? 'Cancel' : 'Done'}</Text>
          </AlertDialogCancel>
          {create.data === undefined ? (
            <Button disabled={address === ''} loading={create.isPending && 'Creating…'} onPress={submit}>
              <Text>Create invite link</Text>
            </Button>
          ) : null}
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
