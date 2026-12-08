import type { ReactNode } from 'react';
import { LayoutSwitch, List, MediaCard, MediaGrid, useListLayout, type ListLayout } from '@/components/ui/kit';
import { TrackRow } from '@/components/jimbo-pending/TrackRow';
import { t } from '@/copy/t';

/** A track's cover as traqfreq keeps it (Plex's picture of the track, fetched once with a GET; 404 → initials). */
export const trackArt = (ratingKey: number | null | undefined) => (ratingKey != null ? `/api/history/art/${ratingKey}` : null);

/** The why button's labels on a row with a cover: short, so the row's time still fits beside it on a phone. */
export const thumbWhy = { showLabel: t('kit.why.short'), hideLabel: t('kit.why.shortHide') };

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
 *  tiles (jimbo-ui's MediaGrid, two across on phones, of square MediaCards). jimbo-ui only, with the pending TrackRow thumb. */
export function TrackItems({ items, layout }: { items: TrackItem[]; layout: ListLayout }) {
  // PX: a track list's digits are its rows' own facts (a position, a time, a title's year): `data-px="fact"`.
  return <div data-px="fact" className="contents">{layout === 'tiles' ? <Tiles items={items} /> : <Rows items={items} />}</div>;
}

function Tiles({ items }: { items: TrackItem[] }) {
  {
    return (
      <MediaGrid size="md">
        {items.map((it) => (
          <MediaCard key={it.key} to={it.to ?? it.tileTo ?? '#'} name={it.title} imageUrl={it.imageUrl} aspect="square"
            sub={it.subtitle} meta={it.facts} />
        ))}
      </MediaGrid>
    );
  }
}

function Rows({ items }: { items: TrackItem[] }) {
  return (
    <List>
      {items.map((it) => (
        <TrackRow key={it.key} position={it.position} imageUrl={it.imageUrl} title={it.title} to={it.to} subtitle={it.subtitle}
          facts={it.facts} detail={it.detail} showLabel={it.showLabel} hideLabel={it.hideLabel} />
      ))}
    </List>
  );
}
