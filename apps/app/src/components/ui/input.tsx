import { fontStyle } from '@/lib/theme';
import { cn } from '@/lib/utils';
import { Platform, TextInput } from 'react-native';

function Input({
  className,
  style,
  ...props
}: React.ComponentProps<typeof TextInput>) {
  return (
    <TextInput
      className={cn(
        'border-input bg-background text-foreground h-14 w-full min-w-0 rounded-lg border px-4 text-base',
        props.editable === false &&
        cn(
          'opacity-50',
          Platform.select({ web: 'disabled:pointer-events-none disabled:cursor-not-allowed' })
        ),
        Platform.select({
          web: cn(
            'placeholder:text-muted-foreground selection:bg-primary selection:text-primary-foreground caret-primary outline-none',
            'focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring',
            'aria-invalid:border-destructive aria-invalid:focus-visible:ring-destructive'
          ),
          native: 'placeholder:text-muted-foreground',
        }),
        className
      )}
      // As in Text: react-native-web's font stack would win over a class.
      style={[fontStyle, style]}
      {...props}
    />
  );
}

export { Input };
