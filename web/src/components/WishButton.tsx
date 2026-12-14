import { useState, type ReactElement } from 'react';
import { Button } from '@/components/ui/button';
import { TextField } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf } from '@/copy/t';
import { failure } from '@/app/imports';
import { WISHLIST_API, wishPost, type WishItem } from '@/app/discover';

/**
 * T47: adding to DISCOVER's wishlist from a list (played not owned, missing tracks, a new release). Every add needs a
 * reason and is logged with its undo (B1), so a page asks for the reason once (`useWish`'s field) and each line gets a
 * button that's off until there is one; an item already on the wishlist says so instead. A domain component
 * (jimbo-ui.json `local`): jimbo-ui's Button, TextField, toast and the app's StatusBadge.
 */
export type Wishes = { reason: string; field: ReactElement; wished: Set<string>; busy: boolean; add: (item: WishItem, name: string) => Promise<void> };

export function useWish(wished: string[], onChanged: () => void): Wishes {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const why = reason.trim();
  const add = async (item: WishItem, name: string) => {
    setBusy(true);
    const r = await wishPost(WISHLIST_API, { ...item, reason: why });
    setBusy(false);
    if (r.ok) {
      toast({ title: r.data.note });
      onChanged();
    } else toast({ title: tf('discover.wish.refused', { name }), body: failure(r, t('discover.wish.refusedBody')), tone: 'error' });
  };
  const field = <TextField label={t('discover.wish.reason')} value={reason} onChange={setReason} hint={t('discover.wish.reasonHint')} />;
  return { reason: why, field, wished: new Set(wished), busy, add };
}

/** One line's way onto the wishlist: "Add to wishlist" (needs the page's reason), or "On the wishlist". */
export function WishButton({ wishes, wish, item, name }: { wishes: Wishes; wish: string; item: WishItem; name: string }) {
  if (wishes.wished.has(wish)) return <StatusBadge state="ready" label={t('discover.wish.on')} />;
  return (
    <Button variant="secondary" size="sm" disabled={!wishes.reason || wishes.busy} onClick={() => wishes.add(item, name)}
      aria-label={tf('discover.wish.addName', { name })}>
      {t('discover.wish.add')}
    </Button>
  );
}
