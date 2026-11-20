import type { ShareResult } from './share';

export type { ShareResult };

/**
 * Copy a link. The clipboard needs a secure context (https or localhost), so
 * on a server reached over plain http it fails, and the caller says to copy
 * the link by hand.
 */
export async function shareLink(url: string): Promise<ShareResult> {
  try {
    if (typeof navigator === 'undefined' || navigator.clipboard === undefined) return 'failed';
    await navigator.clipboard.writeText(url);
    return 'copied';
  } catch {
    return 'failed';
  }
}
