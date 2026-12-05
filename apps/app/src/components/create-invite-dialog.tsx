import { useRef, useState } from 'react';
import { Platform } from 'react-native';

import { CopyValue } from '@/components/copy-value';
import { Field } from '@/components/field';
import { Notice } from '@/components/notice';
import { Spinner } from '@/components/spinner';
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

export function CreateInviteDialog({ api }: { api: ApiClient }) {
  const create = useCreateInvite(api);
  const creating = useRef(false);
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState('');
  const [emailError, setEmailError] = useState<string | null>(null);
  const address = email.trim();

  function submit() {
    if (creating.current || create.data !== undefined) return;
    if (!EMAIL_PATTERN.test(address)) {
      setEmailError(address === '' ? 'Enter an email address.' : 'Enter a valid email address.');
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
    if (!next && creating.current) return;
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
              : 'Copy the link before closing this window.'}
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
          />
        )}
        {create.error !== null ? <Notice tone="error">{messageFor(create.error)}</Notice> : null}
        <AlertDialogFooter>
          <AlertDialogCancel variant={create.data === undefined ? 'ghost' : 'default'} disabled={create.isPending}>
            <Text>{create.data === undefined ? 'Cancel' : 'Done'}</Text>
          </AlertDialogCancel>
          {create.data === undefined ? (
            <Button disabled={address === '' || create.isPending} onPress={submit}>
              {create.isPending ? <Spinner tone="primaryForeground" label="Creating…" /> : null}
              <Text>Create invite link</Text>
            </Button>
          ) : null}
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
