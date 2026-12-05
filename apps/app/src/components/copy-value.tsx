import { Check, Clipboard, Share } from 'lucide-react-native';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Platform, View } from 'react-native';
import { ReduceMotion, ZoomIn } from 'react-native-reanimated';

import { Notice } from '@/components/notice';
import { Button } from '@/components/ui/button';
import { Icon } from '@/components/ui/icon';
import { Label } from '@/components/ui/label';
import { NativeOnlyAnimatedView } from '@/components/ui/native-only-animated-view';
import { Text } from '@/components/ui/text';
import { shareLink, type ShareResult } from '@/lib/share';

const CHECK_MS = 2000;

/** A value to copy (on the web) or share (on phones), with a button that confirms with a check. */
export function CopyValue({
  label,
  value,
  action,
  hideLabel = false,
  onResult,
}: {
  label: string;
  value: string;
  action: string;
  hideLabel?: boolean;
  /** Called with the value that was copied or shared, which may have changed since. */
  onResult?: (result: ShareResult, value: string) => void;
}) {
  const id = useId();
  const [result, setResult] = useState<ShareResult | null>(null);
  // null until the first copy, so the icon doesn't animate when it first appears.
  const [checked, setChecked] = useState<boolean | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  function press() {
    // Cleared first, so a second copy changes the live region and is announced again.
    setResult(null);
    const copying = value;
    void shareLink(copying).then((next) => {
      setResult(next);
      onResult?.(next, copying);
      if (next === 'copied' || next === 'shared') {
        setChecked(true);
        clearTimeout(timer.current);
        timer.current = setTimeout(() => setChecked(false), CHECK_MS);
      }
    });
  }

  const glyph = (
    <Icon
      as={checked === true ? Check : Platform.OS === 'web' ? Clipboard : Share}
      size={18}
      aria-hidden
    />
  );
  return (
    <View className="gap-1.5">
      {hideLabel ? null : <Label nativeID={id}>{label}</Label>}
      <View className="bg-card border-input min-h-14 flex-row items-center gap-2 rounded-lg border ps-4 pe-1.5 py-1">
        <Text
          selectable
          aria-label={hideLabel ? label : undefined}
          aria-labelledby={hideLabel ? undefined : id}
          className="min-w-0 flex-1 break-all text-sm"
        >
          {value}
        </Text>
        <Button variant="ghost" size="icon" aria-label={action} onPress={press}>
          {checked === null ? glyph : <PopIn key={String(checked)}>{glyph}</PopIn>}
        </Button>
      </View>
      {Platform.OS === 'web' ? (
        // The check is the only sign of a copy; screen readers hear this instead.
        <Text aria-live="polite" className="sr-only">
          {checked === true && result === 'copied' ? 'Copied.' : ''}
        </Text>
      ) : null}
      {result === 'failed' ? <Notice>Select the text above to copy it.</Notice> : null}
    </View>
  );
}

function PopIn({ children }: { children: ReactNode }) {
  return (
    <NativeOnlyAnimatedView entering={ZoomIn.duration(200).reduceMotion(ReduceMotion.System)}>
      <View className={Platform.select({ web: 'animate-in fade-in-0 zoom-in-50 duration-200 motion-reduce:animate-none' })}>
        {children}
      </View>
    </NativeOnlyAnimatedView>
  );
}
