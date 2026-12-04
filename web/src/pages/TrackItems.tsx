import type { ReactNode } from 'react';
import { LayoutSwitch, List, MediaCard, MediaGrid, useListLayout, type ListLayout } from '@/components/ui/kit';
import { TrackRow } from '@/components/jimbo-pending/TrackRow';

/** A track's cover as traqfreq keeps it (Plex's picture of the track, fetched once with a GET; 404 → initials). */
export const trackArt = (ratingKey: number | null | undefined) => (ratingKey != null ? `/api/history/art/${ratingKey}` : null);

export type TrackItem = {
  key: string | number;
  position: number;
  title: string;
  subtitle?: string;
  /** Short facts at the end of the row and under a tile (a listen's time, key and BPM). */
  facts?: string;
  imageUrl: string | null;
  /** Where the title goes (the track's page). A tile always links: `tileTo` when the row has no link. */
  to?: string;
  tileTo?: string;
  /** Only where the row needs it to make sense (the Junction's pick): most track lists show none. */
  detail?: ReactNode;
  showLabel?: string;
  hideLabel?: string;
};

/** A list's rows ⇄ tiles choice (jimbo-ui's useListLayout, remembered per list) and its switch for the list's head. */
export function useTrackLayout(key: string): [ListLayout, ReactNode] {
  const [layout, setLayout] = useListLayout(key);
  return [layout, <LayoutSwitch key="layout" value={layout} onChange={setLayout} />];
}

/** A list of tracks or listens, each with its cover: numbered rows (a cover thumb, title, artist · album, facts), or
 *  tiles (jimbo-ui's MediaGrid of square MediaCards). jimbo-ui only, with the pending TrackRow thumb. */
export function TrackItems({ items, layout }: { items: TrackItem[]; layout: ListLayout }) {
  if (layout === 'tiles') {
    return (
      <MediaGrid size="sm">
        {items.map((it) => (
          <MediaCard key={it.key} to={it.to ?? it.tileTo ?? '#'} name={it.title} imageUrl={it.imageUrl} aspect="square"
            sub={it.subtitle} meta={it.facts} />
        ))}
      </MediaGrid>
    );
  }
  return (
    <List>
      {items.map((it) => (
        <TrackRow key={it.key} position={it.position} imageUrl={it.imageUrl} title={it.title} to={it.to} subtitle={it.subtitle}
          facts={it.facts} detail={it.detail} showLabel={it.showLabel} hideLabel={it.hideLabel} />
      ))}
    </List>
  );
}
