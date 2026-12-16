import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { DISCOVER_GATE_API } from '../app/discover';
import { DiscoverGateCard } from './DiscoverNeighbours';

// DISCOVER's gate (d_gate.same): each release only on one side says why, with the artist's MusicBrainz ID in each file.
const A = '00000000-0000-4000-8000-000000000302';
const B = '00000000-0000-4000-8000-0000000003aa';
const only = (title: string, why: string | null, ids: unknown, explained = why !== null) =>
  ({ list: 'out_now', title, artist: 'The Paper Lanterns', date: '2026-10-02', explained, why, ids });
const GATE = {
  passed: false, week: false, checked_at: '2026-12-16T16:56:23Z', copied_at: '2026-12-16T13:52:45Z', tz: 'UTC', jobs: [],
  checks: [{
    id: 'same', passed: false, copied: true, day: '2026-12-16',
    releases: {
      jimbodj: 3, traqfreq: 2, equal: 1, explained: 2, ready: true,
      only_jimbodj: [only('Night Ferry', 'artist_id', { jimbodj: A, traqfreq: B }), only('Year Only', null, { jimbodj: A, traqfreq: A })],
      only_traqfreq: [only('Spring Tide', 'followed', { jimbodj: null, traqfreq: A })],
    },
    phases: { compared: 1, equal: 1, differ: [], missing: [], new: [], ready: true },
  }],
};

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("DISCOVER's gate: releases on one side", () => {
  it('names why each is there, or the IDs when nothing explains it', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === DISCOVER_GATE_API
      ? { ok: true, status: 200, json: async () => GATE } : { ok: false, status: 404, json: async () => ({}) })));
    render(<MemoryRouter><DiscoverGateCard /></MemoryRouter>);
    expect(await screen.findByText(new RegExp(`Night Ferry by The Paper Lanterns \\(Plex gave the artist another MusicBrainz ID since jimbo-dj's last scan: ${A} in jimbo-dj's file, ${B} in traqfreq's\\)`))).toBeTruthy();
    expect(screen.getByText(/Spring Tide by The Paper Lanterns \(followed in one file only/)).toBeTruthy();
    expect(screen.getByText(new RegExp(`Year Only by The Paper Lanterns \\(MusicBrainz ID ${A} in jimbo-dj's file, ${A} in traqfreq's\\)`))).toBeTruthy();
  });
});
