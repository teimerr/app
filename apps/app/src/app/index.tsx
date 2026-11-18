import { DEFAULT_SERVER_URL } from '@teimerr/core';
import { StyleSheet, Text, View } from 'react-native';

export default function HomeScreen() {
  return (
    <View style={styles.container}>
      <Text role="heading" aria-level={1} style={styles.title}>
        Teimerr
      </Text>
      <Text>Server: {DEFAULT_SERVER_URL}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    padding: 16,
  },
  title: {
    fontSize: 32,
    fontWeight: '700',
  },
});
