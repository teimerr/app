import { Link, Redirect } from 'expo-router';
import { Check, ChevronDown, ChevronRight, Plus, UserRound } from 'lucide-react-native';
import { useLayoutEffect, useRef, useState, type ComponentRef } from 'react';
import { Platform, Pressable, TextInput, View } from 'react-native';
import { Path, Rect, Svg } from 'react-native-svg';

import { Notice } from '@/components/notice';
import { Screen } from '@/components/screen';
import { Spinner } from '@/components/spinner';
import { Button } from '@/components/ui/button';
import { Icon } from '@/components/ui/icon';
import { Input } from '@/components/ui/input';
import { Text } from '@/components/ui/text';
import type { ApiClient, Task } from '@/lib/api';
import { useSession } from '@/lib/auth';
import { checkboxKeyboardProps } from '@/lib/checkbox-keyboard';
import { messageFor } from '@/lib/errors';
import { useAddTask, useFailedTaskChange, useSetTaskStatus, useTaskList } from '@/lib/tasks';
import { useColors } from '@/lib/theme';
import { useOnline } from '@/lib/use-online';
import { cn } from '@/lib/utils';

const TITLE_LENGTH = 500;
type RowView = ComponentRef<typeof View>;

/** The task list: add, complete, and reopen tasks. */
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
  const [expanded, setExpanded] = useState(true);
  const rows = useRef(new Map<string, RowView>());
  const disclosure = useRef<RowView>(null);
  const focusAfterToggle = useRef<string | null>(null);

  useLayoutEffect(() => {
    const id = focusAfterToggle.current;
    if (id === null) return;
    focusAfterToggle.current = null;
    // On the web, moving to another list remounts the row and drops keyboard focus.
    (rows.current.get(id) ?? disclosure.current)?.focus();
  }, [tasks]);

  const renderRow = (task: Task, index: number, group: Task[]) => (
    <TaskRow
      key={task.id}
      task={task}
      waiting={waiting.has(task.id)}
      rowRef={(row) => {
        if (row) rows.current.set(task.id, row);
        else rows.current.delete(task.id);
      }}
      className={cn(index === 0 && 'rounded-t-[20px]', index === group.length - 1 && 'rounded-b-[20px]')}
      onToggle={() => {
        if (Platform.OS === 'web') focusAfterToggle.current = task.id;
        setStatus({ id: task.id, status: task.status === 'open' ? 'done' : 'open' });
      }}
    />
  );

  return (
    <Screen title="Tasks" masthead={<TaskHeader />} footer={<NewTask />}>
      {!online ? (
        <Notice>You’re offline, or the server can’t be reached. Changes are kept here and sent once it can.</Notice>
      ) : null}
      {failed !== null ? (
        <Notice tone="error">{`A change wasn’t saved: ${messageFor(failed)}`}</Notice>
      ) : null}
      {tasks === undefined ? (
        error !== null ? (
          <Notice tone="error">{messageFor(error)}</Notice>
        ) : (
          <Spinner label="Loading tasks…" />
        )
      ) : open.length === 0 ? (
        <Text className="text-muted-foreground px-1.5 py-3">
          {done.length > 0 ? 'All caught up.' : 'Add your first task below.'}
        </Text>
      ) : (
        <View role="list" aria-label="Open tasks" className="gap-0.5">
          {open.map(renderRow)}
        </View>
      )}
      {done.length > 0 ? (
        <View className="mt-3">
          <Button
            ref={disclosure}
            variant="ghost"
            className="min-h-12 gap-2.5 self-start px-4"
            aria-expanded={expanded}
            aria-controls={expanded ? 'completed-tasks' : undefined}
            onPress={() => setExpanded(!expanded)}
          >
            <Icon as={expanded ? ChevronDown : ChevronRight} size={16} className="text-muted-foreground" aria-hidden />
            <Text className="text-muted-foreground text-sm">Completed</Text>
            <Text className="text-muted-foreground text-sm tabular-nums">{done.length}</Text>
          </Button>
          {expanded ? (
            <View nativeID="completed-tasks" role="list" aria-label="Completed tasks" className="gap-0.5">
              {done.map(renderRow)}
            </View>
          ) : null}
        </View>
      ) : null}
    </Screen>
  );
}

function TaskHeader() {
  const colors = useColors();
  return (
    <View className="h-[72px] flex-row items-center justify-between">
      <View className="flex-row items-center gap-2.5">
        <Svg width={28} height={28} viewBox="0 0 32 32" aria-hidden>
          <Rect width={32} height={32} rx={9} fill={colors.primary} />
          <Path
            d="M23.5 13a8.2 8.2 0 1 1-7.5-5.2 M16 11v5l4 2.4"
            fill="none"
            stroke={colors.primaryForeground}
            strokeWidth={2.5}
            strokeLinecap="round"
          />
        </Svg>
        <Text role="heading" aria-level={1} aria-label="Tasks" className="text-[22px] font-medium tracking-[-1px]">
          teimerr
        </Text>
      </View>
      <Link href="/account" asChild>
        <Button variant="ghost" size="icon" aria-label="Account">
          <Icon as={UserRound} size={22} className="text-muted-foreground" aria-hidden />
        </Button>
      </Link>
    </View>
  );
}

function NewTask() {
  const [title, setTitle] = useState('');
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const add = useAddTask();
  const disabled = title.trim() === '';
  const submit = () => {
    const trimmed = title.trim();
    if (trimmed === '') return;
    add(trimmed);
    setTitle('');
    input.current?.focus();
  };
  return (
    <View className="bg-accent flex-row items-center gap-1 rounded-full p-1 ps-5 web:focus-within:ring-2 web:focus-within:ring-inset web:focus-within:ring-ring">
      <Input
        ref={input}
        className="h-12 w-auto flex-1 rounded-none border-0 bg-transparent p-0 web:focus-visible:ring-0"
        aria-label="New task"
        placeholder="Add a task…"
        value={title}
        onChangeText={setTitle}
        onSubmitEditing={submit}
        maxLength={TITLE_LENGTH}
        returnKeyType="send"
        submitBehavior="submit"
        autoComplete="off"
      />
      <Button
        size="icon"
        aria-label="Add task"
        className={cn('h-12 w-12', disabled && 'bg-transparent opacity-100')}
        disabled={disabled}
        onPress={submit}
      >
        <Icon as={Plus} size={22} className={disabled ? 'text-muted-foreground' : 'text-primary-foreground'} aria-hidden />
      </Button>
    </View>
  );
}

function TaskRow({
  task,
  waiting,
  className,
  rowRef,
  onToggle,
}: {
  task: Task;
  waiting: boolean;
  className: string;
  rowRef: (row: RowView | null) => void;
  onToggle: () => void;
}) {
  const done = task.status === 'done';
  return (
    <View role="listitem">
      <Pressable
        {...checkboxKeyboardProps(onToggle)}
        ref={rowRef}
        role="checkbox"
        aria-checked={done}
        aria-label={task.title}
        onPress={onToggle}
        className={cn(
          'min-h-[60px] flex-row items-center gap-4 rounded px-4 py-3 active:bg-accent',
          'web:hover:bg-accent web:outline-none web:focus-visible:ring-2 web:focus-visible:ring-inset web:focus-visible:ring-ring',
          !done && 'bg-card',
          className,
        )}
      >
        <View
          className={cn(
            'h-[18px] w-[18px] items-center justify-center rounded-full border-2',
            done ? 'border-primary bg-primary' : 'border-muted-foreground',
          )}
        >
          {done ? <Icon as={Check} size={14} aria-hidden className="text-primary-foreground" /> : null}
        </View>
        <View className="min-w-0 flex-1">
          <Text className={cn('break-words tracking-wide', done && 'text-muted-foreground line-through')}>
            {task.title}
          </Text>
          {waiting ? <Text className="text-muted-foreground text-xs">Waiting to sync</Text> : null}
        </View>
      </Pressable>
    </View>
  );
}
