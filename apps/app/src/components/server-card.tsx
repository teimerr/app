import { Server } from 'lucide-react-native';
import { View } from 'react-native';

import { Icon } from '@/components/ui/icon';
import { Text } from '@/components/ui/text';
import { serverName } from '@/lib/format';

export function ServerCard({ server }: { server: string }) {
  return (
    <View
      role="group"
      aria-label="Server"
      className="bg-card border-border flex-row items-center gap-3 rounded-[20px] border px-4 py-3"
    >
      <View className="bg-accent h-10 w-10 shrink-0 items-center justify-center rounded-full">
        <Icon as={Server} size={20} aria-hidden />
      </View>
      <View className="min-w-0 flex-1">
        <Text className="text-muted-foreground text-sm">Server</Text>
        <Text className="break-words text-lg font-semibold">{serverName(server)}</Text>
      </View>
    </View>
  );
}
