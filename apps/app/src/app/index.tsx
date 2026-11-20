import { Redirect } from 'expo-router';
import { View } from 'react-native';

import { Spinner } from '@/components/spinner';
import { useAuth } from '@/lib/auth';

/** Where the app opens: the tasks when signed in, sign-in otherwise. */
export default function Start() {
  const { state } = useAuth();
  if (state.status === 'loading') {
    return (
      <View className="bg-background flex-1 items-center justify-center">
        <Spinner />
      </View>
    );
  }
  return <Redirect href={state.status === 'signed-in' ? '/tasks' : '/sign-in'} />;
}
