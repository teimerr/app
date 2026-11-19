import { DEFAULT_SERVER_URL } from '@teimerr/core';
import { StyleSheet, Text, View } from 'react-native';

import { fontStyle, useColors } from '../theme';

export default function HomeScreen() {
  const colors = useColors();
  return (
    <View style={styles.container}>
      <Text role="heading" aria-level={1} style={[styles.title, fontStyle, { color: colors.text }]}>
        Teimerr
      </Text>
      <Text style={[fontStyle, { color: colors.muted }]}>Server: {DEFAULT_SERVER_URL}</Text>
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
