import { Spinner } from '@/components/spinner';
import { TextClassContext } from '@/components/ui/text';
import { cn } from '@/lib/utils';
import type { Colors } from '@teimerr/core';
import { cva, type VariantProps } from 'class-variance-authority';
import type { ReactNode } from 'react';
import { Platform, Pressable, View } from 'react-native';

const buttonVariants = cva(
  cn(
    'shrink-0 flex-row items-center justify-center gap-1.5 rounded-full',
    Platform.select({
      web: 'outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background',
    }),
  ),
  {
    variants: {
      variant: {
        default: 'bg-primary',
        destructive: 'bg-destructive',
        outline: 'border border-input',
        secondary: 'bg-secondary',
        ghost: '',
        danger: '',
      },
      size: {
        default: 'min-h-11 px-6 py-2',
        sm: 'min-h-11 px-3 py-2',
        icon: 'h-11 w-11',
      },
      disabled: { true: 'opacity-50', false: '' },
    },
    compoundVariants: [
      { variant: 'default', disabled: false, className: 'active:bg-primary/85 web:hover:bg-primary/90' },
      { variant: 'destructive', disabled: false, className: 'active:bg-destructive/85 web:hover:bg-destructive/90' },
      { variant: ['outline', 'secondary', 'ghost'], disabled: false, className: 'active:bg-accent web:hover:bg-accent' },
      { variant: 'danger', disabled: false, className: 'active:bg-destructive-container web:hover:bg-destructive-container' },
    ],
    defaultVariants: {
      variant: 'default',
      size: 'default',
      disabled: false,
    },
  },
);

const buttonTextVariants = cva(
  'text-foreground text-[15px] font-medium',
  {
    variants: {
      variant: {
        default: 'text-primary-foreground',
        destructive: 'text-destructive-foreground',
        outline: '',
        secondary: 'text-secondary-foreground',
        ghost: '',
        danger: 'text-destructive',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
);

type Variant = NonNullable<VariantProps<typeof buttonVariants>['variant']>;

const spinnerTone: Record<Variant, keyof Colors> = {
  default: 'primaryForeground',
  destructive: 'destructiveForeground',
  outline: 'foreground',
  secondary: 'secondaryForeground',
  ghost: 'foreground',
  danger: 'destructive',
};

/**
 * What `loading` does to anything styled as a button (Button, and the alert
 * dialog's Action and Cancel). While it is set, it is the spinner's label: the
 * button can't be pressed, and a spinner covers its content, which keeps its
 * place so the button keeps its size and nothing around it moves.
 */
type Loading = { loading?: string | false };

function buttonLoading(
  variant: Variant | null | undefined,
  loading: Loading['loading'],
  disabled: boolean | null | undefined,
) {
  const busy = typeof loading === 'string';
  const textClass = buttonTextVariants({ variant });
  return {
    disabled: disabled === true || busy,
    textClass: busy ? cn(textClass, 'opacity-0') : textClass,
    spinner: busy ? (
      <View className="absolute inset-0 items-center justify-center" pointerEvents="none">
        <Spinner tone={spinnerTone[variant ?? 'default']} label={loading} />
      </View>
    ) : null,
    busy,
  };
}

type ButtonProps = Omit<React.ComponentProps<typeof Pressable>, 'children'> &
  VariantProps<typeof buttonVariants> &
  Loading & { children?: ReactNode };

function Button({ className, variant, size, disabled, loading, children, ...props }: ButtonProps) {
  const state = buttonLoading(variant, loading, disabled);
  return (
    <TextClassContext.Provider value={state.textClass}>
      <Pressable
        className={cn(buttonVariants({ variant, size, disabled: state.disabled }), className)}
        disabled={state.disabled}
        aria-busy={state.busy}
        role="button"
        {...props}
      >
        {children}
        {state.spinner}
      </Pressable>
    </TextClassContext.Provider>
  );
}

export { Button, buttonLoading, buttonTextVariants, buttonVariants };
export type { ButtonProps, Loading };
