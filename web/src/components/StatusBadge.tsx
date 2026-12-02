import { Badge } from '@/components/ui/badge';

/** traqfreq's three states (F4): ready, needs something, off. */
export type StatusState = 'ready' | 'needs' | 'off';

const VARIANT = { ready: 'default', needs: 'highlight', off: 'secondary' } as const;

/**
 * A state as a word on a flat Badge (replaces the old kit's Status): ready → the accent, needs → the highlight,
 * off → muted. The word always stays, so colour is never the only sign (F4). A domain mapping onto jimbo-ui's
 * Badge (jimbo-ui.json `local`).
 */
export function StatusBadge({ state, label }: { state: StatusState; label: string }) {
  return <Badge variant={VARIANT[state]} data-state={state}>{label}</Badge>;
}
