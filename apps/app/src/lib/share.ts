import { Share } from 'react-native';

/** Hand a link on: the share sheet on phones (share.web.ts copies it on the web). */
export type ShareResult = 'shared' | 'copied' | 'failed';

export async function shareLink(url: string): Promise<ShareResult> {
  try {
    await Share.share({ message: url });
    return 'shared';
  } catch {
    return 'failed';
  }
}
