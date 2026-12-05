import { TextClassContext } from '@/components/ui/text';
import { cn } from '@/lib/utils';
import { cva, type VariantProps } from 'class-variance-authority';
import { Platform, Pressable } from 'react-native';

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

type ButtonProps = React.ComponentProps<typeof Pressable> & VariantProps<typeof buttonVariants>;

function Button({ className, variant, size, disabled, ...props }: ButtonProps) {
  return (
    <TextClassContext.Provider value={buttonTextVariants({ variant })}>
      <Pressable
        className={cn(buttonVariants({ variant, size, disabled: disabled === true }), className)}
        disabled={disabled}
        role="button"
        {...props}
      />
    </TextClassContext.Provider>
  );
}

export { Button, buttonTextVariants, buttonVariants };
export type { ButtonProps };
