import { useId, useState } from 'react';
import { View } from 'react-native';

import { Notice } from '@/components/notice';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Text } from '@/components/ui/text';
import { shareLink, type ShareResult } from '@/lib/share';

export function CopyValue({
  label,
  value,
  action,
  hideLabel = false,
}: { label: string; value: string; action: string; hideLabel?: boolean }) {
  const id = useId();
  const [result, setResult] = useState<ShareResult | null>(null);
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
        <Button variant="ghost" size="sm" onPress={() => void shareLink(value).then(setResult)}>
          <Text>{action}</Text>
        </Button>
      </View>
      {result === 'copied' ? <Notice>Copied.</Notice> : null}
      {result === 'failed' ? <Notice>Select the text above to copy it.</Notice> : null}
    </View>
  );
}
