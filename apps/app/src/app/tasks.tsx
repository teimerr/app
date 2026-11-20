import { Link, Redirect } from 'expo-router';
import { Check } from 'lucide-react-native';
import { useState } from 'react';
import { Platform, Pressable, View } from 'react-native';

import { Notice } from '@/components/notice';
import { Screen } from '@/components/screen';
import { Spinner } from '@/components/spinner';
import { Button } from '@/components/ui/button';
import { Icon } from '@/components/ui/icon';
import { Input } from '@/components/ui/input';
import { Text } from '@/components/ui/text';
import type { ApiClient, Task } from '@/lib/api';
import { useSession } from '@/lib/auth';
import { messageFor } from '@/lib/errors';
import { useAddTask, useFailedTaskChange, useSetTaskStatus, useTaskList } from '@/lib/tasks';
import { useOnline } from '@/lib/use-online';
import { cn } from '@/lib/utils';

const TITLE_LENGTH = 500;

/** A minimal task list: add a task, complete or reopen one. */
export default function Tasks() {
  const session = useSession();
  if (session === null) return <Redirect href="/" />;
  return <TaskList key={session.id} api={session.api} />;
}

function TaskList({ api }: { api: ApiClient }) {
  const { tasks, waiting, error } = useTaskList(api);
  const online = useOnline();
  const setStatus = useSetTaskStatus();
  const failed = useFailedTaskChange();
  const open = tasks?.filter((task) => task.status === 'open') ?? [];
  const done = tasks?.filter((task) => task.status === 'done') ?? [];

  return (
    <Screen
      title="Tasks"
      aside={
        <Link href="/account" asChild>
          <Button variant="ghost" size="sm">
            <Text>Account</Text>
          </Button>
        </Link>
      }
    >
      {!online ? (
        <Notice>You’re offline, or the server can’t be reached. Changes are kept here and sent once it can.</Notice>
      ) : null}
      {failed !== null ? (
        <Notice tone="error">{`A change wasn’t saved: ${messageFor(failed)}`}</Notice>
      ) : null}
      <NewTask />
      {tasks === undefined ? (
        error !== null ? (
          <Notice tone="error">{messageFor(error)}</Notice>
        ) : (
          <Spinner label="Loading tasks…" />
        )
      ) : tasks.length === 0 ? (
        <Text className="text-muted-foreground">No tasks yet. Add one above.</Text>
      ) : (
        <View role="list" aria-label="Tasks" className="gap-1">
          {[...open, ...done].map((task) => (
            <TaskRow
              key={task.id}
              task={task}
              waiting={waiting.has(task.id)}
              onToggle={() => setStatus({ id: task.id, status: task.status === 'open' ? 'done' : 'open' })}
            />
          ))}
        </View>
      )}
    </Screen>
  );
}

function NewTask() {
  const [title, setTitle] = useState('');
  const add = useAddTask();
  const submit = () => {
    const trimmed = title.trim();
    if (trimmed === '') return;
    add(trimmed);
    setTitle('');
  };
  return (
    <View className="flex-row gap-2">
      <Input
        className="flex-1"
        aria-label="New task"
        placeholder="Add a task…"
        value={title}
        onChangeText={setTitle}
        onSubmitEditing={submit}
        maxLength={TITLE_LENGTH}
        returnKeyType="done"
        submitBehavior="submit"
        autoComplete="off"
      />
      <Button onPress={submit}>
        <Text>Add</Text>
      </Button>
    </View>
  );
}

function TaskRow({ task, waiting, onToggle }: { task: Task; waiting: boolean; onToggle: () => void }) {
  const done = task.status === 'done';
  return (
    <View role="listitem">
      {/* The box and the title are one control, so the whole row toggles. */}
      <Pressable
        role="checkbox"
        aria-checked={done}
        aria-label={task.title}
        onPress={onToggle}
        className={cn(
          'flex-row items-center gap-3 rounded-md px-2 py-2',
          Platform.select({
            web: 'hover:bg-accent focus-visible:ring-ring/50 outline-none focus-visible:ring-[3px]',
          }),
        )}
      >
        <View
          className={cn(
            'h-6 w-6 items-center justify-center rounded-md border',
            done ? 'border-primary bg-primary' : 'border-input bg-background',
          )}
        >
          {done ? <Icon as={Check} size={16} aria-hidden className="text-primary-foreground" /> : null}
        </View>
        <View className="min-w-0 flex-1">
          <Text className={cn('break-words', done && 'text-muted-foreground line-through')}>
            {task.title}
          </Text>
          {waiting ? <Text className="text-muted-foreground text-xs">Waiting to sync</Text> : null}
        </View>
      </Pressable>
    </View>
  );
}
