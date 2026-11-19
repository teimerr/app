import { Platform, Share } from 'react-native';

/** Hand a link on: the share sheet on phones, the clipboard on the web. */
export async function shareLink(url: string): Promise<'shared' | 'copied'> {
  if (Platform.OS === 'web') {
    await navigator.clipboard.writeText(url);
    return 'copied';
  }
  await Share.share({ message: url });
  return 'shared';
}
