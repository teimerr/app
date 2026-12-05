import { Link, type Href } from 'expo-router';
import { ChevronLeft } from 'lucide-react-native';
import type { ReactNode } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/ui/button';
import { Icon } from '@/components/ui/icon';
import { Text } from '@/components/ui/text';
import { useKeyboardInset } from '@/lib/keyboard-inset';
import { cn } from '@/lib/utils';

const COLUMN = 'w-full max-w-[568px]';

/** A screen's frame: one column, a heading, room for the system bars. */
export function Screen({
  title,
  back,
  masthead,
  footer,
  centered = false,
  children,
}: {
  title: string;
  back?: { href: Href; label: string };
  masthead?: ReactNode;
  footer?: ReactNode;
  centered?: boolean | 'wide';
  children: ReactNode;
}) {
  return (
    <SafeAreaView className="bg-background flex-1">
      <KeyboardAvoidingView
        className="flex-1"
        behavior={footer && Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <ScrollView
          className="flex-1"
          contentContainerClassName={cn(
            'items-center px-5 pb-4',
            centered === true && 'grow justify-center',
            centered === 'wide' && 'min-[672px]:grow min-[672px]:justify-center min-[672px]:py-4',
          )}
          keyboardShouldPersistTaps="handled"
        >
          <View
            role="main"
            aria-label={title}
            className={cn(
              COLUMN,
              masthead ? 'gap-2 min-[672px]:gap-3 min-[672px]:pt-6' : 'gap-[18px] pt-5',
              centered === true && 'items-center',
              centered === 'wide' && 'min-[672px]:pt-0',
            )}
          >
            {back ? <BackLink {...back} /> : null}
            {masthead ?? (
              <Text
                role="heading"
                aria-level={1}
                className={cn(
                  'text-[29px] font-medium leading-tight tracking-[-1.3px] sm:text-4xl sm:tracking-[-1.6px]',
                  centered === 'wide' && 'min-[672px]:text-center',
                )}
              >
                {title}
              </Text>
            )}
            {children}
          </View>
        </ScrollView>
        {footer ? <ScreenFooter>{footer}</ScreenFooter> : null}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

function BackLink({ href, label }: { href: Href; label: string }) {
  return (
    <Link href={href} asChild>
      <Button variant="ghost" size="sm" className="self-start px-2.5">
        <Icon as={ChevronLeft} size={16} className="text-muted-foreground" aria-hidden />
        <Text className="text-muted-foreground">{label}</Text>
      </Button>
    </Link>
  );
}

function ScreenFooter({ children }: { children: ReactNode }) {
  const keyboardInset = useKeyboardInset();
  return (
    <View className="items-center px-5 py-3" style={{ marginBottom: keyboardInset }}>
      <View className={COLUMN}>{children}</View>
    </View>
  );
}

/** A titled group of a screen's content. */
export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View className="border-border gap-3 border-t pt-5">
      <Text role="heading" aria-level={2} className="text-lg font-medium">
        {title}
      </Text>
      {children}
    </View>
  );
}
