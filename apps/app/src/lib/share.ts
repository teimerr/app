import { Share } from 'react-native';

/**
 * Hand a link on: the share sheet on phones (share.web.ts copies it on the
 * web). `dismissed` is a share sheet closed without sharing, which only iOS
 * reports.
 */
export type ShareResult = 'shared' | 'dismissed' | 'copied' | 'failed';

export async function shareLink(url: string): Promise<ShareResult> {
  try {
    const { action } = await Share.share({ message: url });
    return action === Share.dismissedAction ? 'dismissed' : 'shared';
  } catch {
    return 'failed';
  }
}
