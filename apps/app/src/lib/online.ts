import { focusManager, onlineManager } from '@tanstack/react-query';
import { addNetworkStateListener, getNetworkStateAsync } from 'expo-network';
import { AppState } from 'react-native';

/**
 * Tells TanStack Query when the phone is online and when the app is in front,
 * so paused changes go out once the network is back and screens refetch when
 * the app returns. The web build uses the browser's events (online.web.ts).
 */
export function watchConnectivity(): () => void {
  onlineManager.setEventListener((setOnline) => {
    void getNetworkStateAsync().then((state) => setOnline(state.isConnected !== false));
    const subscription = addNetworkStateListener((state) => setOnline(state.isConnected !== false));
    return () => subscription.remove();
  });
  const appState = AppState.addEventListener('change', (status) => {
    focusManager.setFocused(status === 'active');
  });
  return () => appState.remove();
}
