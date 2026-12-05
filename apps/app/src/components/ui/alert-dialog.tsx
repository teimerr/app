import { buttonLoading, buttonVariants, type Loading } from '@/components/ui/button';
import { NativeOnlyAnimatedView } from '@/components/ui/native-only-animated-view';
import { TextClassContext } from '@/components/ui/text';
import { cn } from '@/lib/utils';
import * as AlertDialogPrimitive from '@rn-primitives/alert-dialog';
import * as React from 'react';
import { KeyboardAvoidingView, Platform, View, type ViewProps } from 'react-native';
import { FadeIn, FadeOut, ReduceMotion } from 'react-native-reanimated';
import { FullWindowOverlay as RNFullWindowOverlay } from 'react-native-screens';

const AlertDialog = AlertDialogPrimitive.Root;

const AlertDialogTrigger = AlertDialogPrimitive.Trigger;

const AlertDialogPortal = AlertDialogPrimitive.Portal;

const FullWindowOverlay = Platform.OS === 'ios' ? RNFullWindowOverlay : React.Fragment;

function AlertDialogOverlay({
  className,
  children,
  ...props
}: Omit<React.ComponentProps<typeof AlertDialogPrimitive.Overlay>, 'asChild'> & {
    children?: React.ReactNode;
  }) {
  return (
    <FullWindowOverlay>
      <AlertDialogPrimitive.Overlay
        className={cn(
          'absolute inset-0 z-50 flex items-center justify-center bg-scrim/45 p-4',
          Platform.select({
            web: 'animate-in fade-in-0 fixed',
          }),
          className
        )}
        {...props}
        asChild={Platform.OS !== 'web'}>
        <NativeOnlyAnimatedView
          entering={FadeIn.duration(200).delay(50).reduceMotion(ReduceMotion.System)}
          exiting={FadeOut.duration(150).reduceMotion(ReduceMotion.System)}
          as="Pressable">
          <>{children}</>
        </NativeOnlyAnimatedView>
      </AlertDialogPrimitive.Overlay>
    </FullWindowOverlay>
  );
}

function AlertDialogContent({
  avoidKeyboard = false,
  className,
  portalHost,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Content> & {
  avoidKeyboard?: boolean;
    portalHost?: string;
  }) {
  const content = (
    <AlertDialogPrimitive.Content
      className={cn(
        'bg-popover z-50 flex w-full max-w-[416px] flex-col gap-4 rounded-[28px] p-6',
        Platform.select({
          web: 'animate-in fade-in-0 zoom-in-95 duration-200',
        }),
        className
      )}
      {...props}
    />
  );
  return (
    <AlertDialogPortal hostName={portalHost}>
      <AlertDialogOverlay>
        {avoidKeyboard && Platform.OS === 'ios' ? (
          <KeyboardAvoidingView
            className="w-full flex-1 items-center justify-center"
            behavior="padding"
          >
            {content}
          </KeyboardAvoidingView>
        ) : content}
      </AlertDialogOverlay>
    </AlertDialogPortal>
  );
}

function AlertDialogHeader({ className, ...props }: ViewProps) {
  return (
    <TextClassContext.Provider value="text-left">
      <View className={cn('flex flex-col gap-2', className)} {...props} />
    </TextClassContext.Provider>
  );
}

function AlertDialogFooter({ className, ...props }: ViewProps) {
  return (
    <View
      className={cn('flex-row flex-wrap justify-center gap-3', className)}
      {...props}
    />
  );
}

function AlertDialogTitle({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Title>) {
  return (
    <AlertDialogPrimitive.Title
      className={cn('text-popover-foreground text-lg font-medium', className)}
      {...props}
    />
  );
}

function AlertDialogDescription({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Description>) {
  return (
    <AlertDialogPrimitive.Description
      className={cn('text-popover-foreground text-base', className)}
      {...props}
    />
  );
}

function AlertDialogAction({
  className,
  disabled,
  loading,
  children,
  ...props
}: Omit<React.ComponentProps<typeof AlertDialogPrimitive.Action>, 'children'> &
  Loading & { children?: React.ReactNode }) {
  const state = buttonLoading('danger', loading, disabled);
  return (
    <TextClassContext.Provider value={state.textClass}>
      <AlertDialogPrimitive.Action
        className={cn(buttonVariants({ variant: 'danger', disabled: state.disabled }), className)}
        disabled={state.disabled}
        aria-busy={state.busy}
        {...props}
      >
        {children}
        {state.spinner}
      </AlertDialogPrimitive.Action>
    </TextClassContext.Provider>
  );
}

function AlertDialogCancel({
  className,
  variant = 'ghost',
  disabled,
  loading,
  children,
  ...props
}: Omit<React.ComponentProps<typeof AlertDialogPrimitive.Cancel>, 'children'> &
  Loading & { variant?: 'ghost' | 'default'; children?: React.ReactNode }) {
  const state = buttonLoading(variant, loading, disabled);
  return (
    <TextClassContext.Provider value={state.textClass}>
      <AlertDialogPrimitive.Cancel
        className={cn(buttonVariants({ variant, disabled: state.disabled }), className)}
        disabled={state.disabled}
        aria-busy={state.busy}
        {...props}
      >
        {children}
        {state.spinner}
      </AlertDialogPrimitive.Cancel>
    </TextClassContext.Provider>
  );
}

export {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogTitle,
  AlertDialogTrigger,
};
