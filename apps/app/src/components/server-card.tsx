import { ArrowLeftRight, Server } from 'lucide-react-native';
import { View } from 'react-native';

import { Button } from '@/components/ui/button';
import { Icon } from '@/components/ui/icon';
import { Text } from '@/components/ui/text';
import { serverName } from '@/lib/format';

const cardClass = 'bg-card border-border flex-row items-center gap-3 rounded-[20px] border px-4 py-3';

export function ServerCard({ server, onPress, disabled }: {
  server: string;
  onPress?: () => void;
  disabled?: boolean;
}) {
  const name = serverName(server);
  const details = (
    <>
      <View className="bg-accent h-10 w-10 shrink-0 items-center justify-center rounded-full">
        <Icon as={Server} size={20} aria-hidden />
      </View>
      <View className="min-w-0 flex-1">
        <Text className="text-muted-foreground text-sm">Server</Text>
        <Text className="break-words text-lg font-semibold">{name}</Text>
      </View>
    </>
  );

  if (onPress) {
    return (
      <Button
        variant="ghost"
        className={cardClass}
        aria-label={`Change server (${name})`}
        disabled={disabled}
        onPress={onPress}
      >
        {details}
        <Icon as={ArrowLeftRight} size={20} className="text-muted-foreground" aria-hidden />
      </Button>
    );
  }

  return (
    <View role="group" aria-label="Server" className={cardClass}>
      {details}
    </View>
  );
}
