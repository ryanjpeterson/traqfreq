# TX1–TX5: Every number and tag opens its own page (PX)

Ryan asked for this on 2026-12-03, as a phase of its own after P6: **every metric and every tag anywhere in the app can be clicked.** Each one opens a page that brings together what is known about it: its rows, how it is counted, and where else it turns up. The page also shows related items: neighbouring tags, and the artists, albums, playlists and periods it touches. It builds on the product rule "every number can show its rows" (F1, W3), which traqfreq has followed since T5 but never checked everywhere.

**Gate: every number and every tag goes somewhere.** It has three checks, on the fixture in CI and on live data with `scripts/px_gate.py --url http://macmini:4492` (TX5; exit 0 means passed, recorded in HANDOFF as P1–P5 were):
1. **The crawl.** Every page in the route table is rendered on its answers file (`*.answers.json`, the way every page test is). Each number and each tag name in it is a link, and each link resolves: `parseRoute` gives a number, tag, entity or period page, never Not found. A number that isn't a metric (a date, a rank, a version: see "What counts as a number") carries its kind. Nothing is left over. The list of known gaps (`web/src/test/px-gaps.json`) is empty.
2. **Every number adds up.** For every metric in the registry (`GET /api/numbers`), with each set of parameters a page used in check 1 (written to `px-params.json` by the crawl) and on live data with the parameters the pages show: the number page answers, its rule is not empty, and its value equals the total of its rows. When it has no rows, it says why (`rows: null` with `why`). "Nothing counts twice" becomes a test.
3. **Every tag has a page.** For every tag in the ladder, every analyzer style and mood in use, and every Plex spelling, the tag page answers. It shows its rows (albums, tracks, plays) with their rules, and its related items follow the rules below. Each related item is a link that resolves, and each count beside a related item equals its rows.

PX only reads. It adds pages, one API family (`/api/numbers`), filters on rows endpoints that exist already, and links. It changes no count, no rule and no stored data, and it writes nothing to traqfreq's databases, to jimbo-dj's, to Plex or to the servers. Every existing number keeps its value. Every existing rows page keeps its URL.

## Where it lives
PX adds no module and no switch. A number's page belongs to the module of the number (its line colour and `SectionMark`): `/history/n/<metric>?…`, `/library/n/<metric>?…`, `/tags/n/<metric>?…`, `/setup/n/<metric>?…`. Playlists stay under LIBRARY (L1), as in P5. A tag's page stays where T23 put it, `/tags/tag/<key>`, and grows. The other kinds of tag get their own pages beside it (below).

## What's there now (read at 709c0ab)
Found by reading every page in `web/src/pages` and the routes in `src/traqfreq/app.py`.

**How numbers link today.** There are four ways:
- `NumLink` (`components/NumLink.tsx`), an inline `.link-action`, in 40 places.
- jimbo-ui's `StatTile to`, `BarChart` items with `to`, `RankedList` items with `href`, and `Heatmap to`.
- A `Line` or `KeyValue` with a `NumLink` inside.
- The gate cards' rule text: `Check rule`, and the `rules` dict that many answers already carry (`history.overview`, `entities.*`, `counted`, `tagpages.RULES`, `identity.RULES`, `ask.RULES`, every gate).

Every link goes to a **rows page**, a list with filters in its query string. There are 18 rows pages:

| Rows page | API | Row kind |
|---|---|---|
| `/history/listens` | `/api/history/listens` (status, source, year, period, artist, song, album, matched, of, gap, start/end, hour, weekday, artist_tag) | listen |
| `/library/tracks` | `/api/library/tracks` | track |
| `/library/albums`, `/library/artists` | `/api/library/albums`, `…/artists` | album, artist |
| `/library/plays` | `/api/library/plays` | listen (of an album, artist or track) |
| `/setup/servers/copies`, `/setup/servers/matches` | `/api/servers/copies`, `…/matches` | copy, match |
| `/tags/albums`, `/tags/artists`, `/tags/list`, `/tags/tracks` | `/api/tags/albums`, `…/artists`, `…/ladder`, `…/tracks` | album, artist, tag, track |
| `/tags/proposals/albums` | `/api/tags/proposals/albums` | album |
| `/library/playlists/rows`, `/library/junction/rows`, `/library/junction/reach`, `/library/junction/ask`, `/library/playlists/copies` | the matching `/api/playlists/…` and `/api/junction/…` | track, copy |

**The gaps in numbers.** These numbers are plain text, with no rows page:
- **HISTORY.**
  - Overview: Listens (the tile; Plays and Artists heard link) and the by-source lines.
  - Years: all six recap tiles (hours, artists, albums, songs, new artists, days played) and their changes, plus the recap trend charts.
  - Wrapped: hours, artists and songs (Plays links).
  - Counted once: its bars, except "not found".
  - Compare: every number (both sides).
  - Imports: every count (each import's listens, undone and redone).
- **LIBRARY.**
  - Overview: the by-source bars (`Library.tsx` 246).
  - A track: Plex plays, last played and its analysis facts.
  - Compare: every number.
  - Playlists: the bans line (songs, artists, styles), the reasons line, and every count on the push preview, the log and the jobs (`PlaylistWrites`, `PlaylistJobs`).
- **TAGS.**
  - The fix plan and its batches (`TagsFix`), the files job (`TagFiles`).
  - The proposals check lines (`PartLine`).
  - The per-track check counts (`TagsTracks`).
- **SETUP.**
  - The legacy summary's table rows.
  - Cut-overs: copy counts, check counts and runs.
  - Analyzer: done, remaining, errors, rate and workers.
  - Jobs and Log: each run's counts.
  - Backups: each table's rows, kept and removed.
  - The servers gate (`ServersGate`, 11 counts) and the P1/P2/P5 gate cards' summaries, where only the card's button links.

**The gaps in tags.** Only genre tags on TAGS link. These are shown as plain text:
- A track's analyzer styles and the tags that differ from its album (`TagsTracks` 42–45, joined with commas).
- A track's moods (`LibraryEntities` 408).
- The proposals' tag names (`TagsProposals` 46, 107: the row links to its albums, not to the tag).
- The Ask box's styles (`JunctionAsk` 99: they link to the nearest tracks, not to the style).
- Style and genre conditions in a playlist's lines (`ConditionGroup` rows).
- Junk Plex spellings (`TagsTracks` 152, `x.junk ? x.raw`).
- LIBRARY's album, artist and track pages show no tags at all.

**The thin tag page.** T23's `/tags/tag/<key>` (`tagpages.py`) shows:
- the ladders, the children, the spellings and the rules that made it, the movement;
- its numbers (albums carrying it, albums under it, albums missing it, artists, live tracks, plays, sound, the sound profile), each opening its rows.

It has no related artists, albums or playlists, no periods, and no neighbours beyond the ladder and the movement. Styles, moods and spellings have no page.

## What counts as a number
A **number**, in PX, is an aggregate over rows: a count, a sum, a share, an average, a change between two periods. Each number is a metric in the registry and links to its number page. The crawl looks for digits in the page's text and accepts only these:
- **Inside a link** to a number, entity, tag or period page. A `RankedList` row, a `StatTile to` and a `BarChart` column with `to` all count as links.
- **Marked with its kind**, with `data-px="<kind>"` on the nearest element, from this fixed list:
  - `date` and `time`: a day, a stamp, a run's length.
  - `rank`: a position in a list.
  - `pager`: "1–50 of 312". The total is a number and links to the same page's number page.
  - `version`: jimbo-ui, an analyzer, a schema.
  - `setting`: a value in an input, a slider or a time of day set on SETUP.
  - `id`: a key, a port, a sha.
  - `fact`: one row's own value, such as a track's BPM, bitrate or file size, or a playlist's n.
  - `label`: a number that is part of a name ("Top 10", "Daily mix 2").
  - `config`: the whole `/jimbo-ui` page.
  - `axis`: chart ticks.

Every kind except `config` is put on by the component that renders it (`NumLink`, the date helpers in `app/time.ts`, `blocks.tsx`). Pages don't set it by hand. A digit outside a link and without a kind fails the crawl.

**Period labels are links.** A year, a month or a day shown as a period (Years' list, a heatmap day, an album's year, the date range on a history line) opens its period page: `/history/wrapped?period=YYYY | YYYY-MM | YYYY-MM-DD`, which is the period page T8 built. A period isn't a number, so it carries `date` only when it isn't a period (a run's stamp, a file's date).

## A number's page
**URL:** `/<module>/n/<metric>?<params>`. The params are the filters of the metric's rows, in the same names its rows endpoint takes (`?period=2024&artist=123`). Bad or missing params give Not found with the reason. `NumLink`, `StatTile to`, `BarChart to` and `RankedList href` all point at number pages from TX1 on. Each module's helper builds the link (`numHref(metric, params)` in `app/numbers.ts`), so no page builds a number URL by hand.

**API:** `GET /api/numbers` lists the registry: each metric's `id`, module, label key, row kind, params (each with its name, its type, and whether it's required), rule, and `shown_on`, the routes that show it. `GET /api/numbers/{id}?<params>` answers:

```json
{ "id": "history.plays", "module": "H", "label": "Plays", "params": {"period": "2024"},
  "value": 4182, "unit": "play",
  "rule": "listens WHERE counted = 1 (a play: not too short, not a repeat, not a duplicate), in the listening time zone",
  "rules": {"counted": "…", "period": "…"},
  "rows": {"kind": "listen", "api": "/api/history/listens?status=play&period=2024", "href": "/history/listens?status=play&period=2024",
           "total": 4182, "first": [ …the first 20 rows… ]},
  "why": null,
  "periods": [{"period": "2024-01", "value": 301, "href": "/history/n/plays?period=2024-01"}, …],
  "facets": {"artist": [{"key": …, "name": …, "value": 211, "href": "/history/n/plays?period=2024&artist=…"}, …],
             "album": […], "tag": […]},
  "elsewhere": [{"id": "library.plays", "value": 4190, "href": …, "differs": "LIBRARY counts every source's plays of library tracks; HISTORY counts plays with or without a library track"}],
  "shown_on": ["/history", "/history/wrapped?period=2024"] }
```

**The registry** (`src/traqfreq/numbers.py`) is one entry per metric. Each entry has:
- `id` (`<module>.<name>`) and a label string key;
- the row kind;
- the rows function, the one the existing rows endpoint already calls (`history.listens`, `library.tracks`, `entities.plays`, `tags.albums`, …), so the rows the number page shows and counts are the rows the rows page lists;
- the value function, the one the page's answer already uses, so the number on the page is the number in the registry;
- the params;
- the rule, taken from the `rules` dict the module's answer already carries;
- for some metrics, `elsewhere` pairs (below).

**No metric is computed a second way.** When a page shows a number the registry doesn't have, that number's entry is added, with the function that page's answer calls. Check 2 compares that value with the total of its rows. Where they differ, the difference is a bug in the rows, never "explained" in the rule.

**How it's counted** is shown the way the gate cards show it:
- the rule in words first (`Note`, as `Check rule` does);
- then each part rule from `rules`, named;
- for SQL-shaped rules (HISTORY's `listens WHERE …`), the SQL itself behind a "Show the query" `Accordion` with jimbo-ui's `CodeBlock`;
- the source of the rule: "jimbo-dj's rule, vendored at 1d8a7cb", or "traqfreq's rule (T7)", from the module.

The rule text is the one string the module's answer already carries. PX copies none of it into `strings.json`, because it's data from the API, as the gate cards' rules are. Labels and headings go into `strings.json` (`px.*`).

**The page, top to bottom:**
1. **Header** (`PageHeader` with the module's `SectionMark`): the label, the params in words ("Plays · 2024 · Slowdive"), the value as its `count`, and a back link to where it came from (`backHref`).
2. **How it's counted:** the rule, the part rules, the query.
3. **The rows:** the first 20, in the rows page's own row component (`TrackRow`, `EntityRow`, `KeyValue` lines), and "All 4,182 rows" to the existing rows page with the same filters. The rows pages stay as they are. Each gains one link back, "About this number", to its number page (`rowsToNumber` in `app/numbers.ts` maps a rows URL back to its metric).
4. **Over time** (`periods`), when its rows have a time (listens, imports, runs, backups, a track's added date): a `BarChart` by year, or by month inside a year, or by day inside a month. Each bar is the same metric with the period param, so each bar opens its number page.
5. **What's in these rows** (`facets`): for each facet of the row kind, the top 10 as a `RankedList`, each opening the same metric narrowed to that item. The facets of each row kind are below.
6. **Elsewhere:**
   - the same rows counted another way (`elsewhere`, each with its value and why it differs);
   - the pages that show this number (`shown_on`, as links);
   - the gate that checks it, if one does: its card's check, by name, and its compare page.

**Facets by row kind.** Every facet comes from columns the rows already have, read the way the rows page reads them:
- **listen:** artist, album, song (`match_key`), tag (jimbo-dj's per-track rule through the library track, as Top genres counts), source, year.
- **track:** artist, album, tag, decade (the album's year), server (P3's copies), playlist (traqfreq's saved playlists holding it).
- **album:** artist, tag, decade.
- **artist:** tag.
- **copy and match:** server, problem or tier.
- **run, import and backup:** job or source, outcome. These row kinds get no facets beyond that. Their rows are log entries.
- **tag:** broad tag.

**Elsewhere pairs** are written by hand in the registry, one line of why per pair. They connect the numbers that share rows but count them differently:
- HISTORY plays and LIBRARY plays;
- a track's Plex plays and its HISTORY plays;
- a tag's plays and its artists' plays;
- P3's copies per server;
- the tracks a playlist's line matches and the tracks it picks.

A pair is shown only when both numbers answer for the same params.

**Numbers with no rows.** Some numbers' rows are not served:
- a backup's table rows (they are in the backup file);
- the analyzer's rate (a rate, not rows);
- jimbo-dj's stored numbers on the compare pages (its side, not traqfreq's).

These number pages answer `rows: null` with `why` in words ("rows kept in the backup file, not served"; "jimbo-dj's stored value, read from `library.stats`"), the rule, and the rest. Check 2 accepts `rows: null` only with a `why`, and only for metrics marked `rowless` in the registry. The compare pages' jimbo-dj side links to the traqfreq side's number page, with both values.

## A tag's page
**Kinds of tag**, each with a page:
- **genre:** a ladder key. `/tags/tag/<key>` (T23), grown.
- **style:** an analyzer style. When the style names a tag in use (`tagpages` already maps them for the sound count), it opens that genre's page at its Sound part. Otherwise it gets `/tags/style/<name>`: the tracks that keep it, with jimbo-dj's style rule.
- **mood:** an analyzer mood. `/tags/mood/<name>`: the tracks whose analysis keeps it, read from the analysis copy (`track_features`, as LIBRARY's track page reads it).
- **spelling:** a Plex genre as Plex spells it.
  - A spelling that the tag rules turn into a tag opens that tag's page at its spellings (`#spelling-<n>`).
  - A junk spelling gets `/tags/spelling/<raw>`: the albums, artists and tracks carrying it, and the tag rule that drops it.

Every place a tag is shown renders it through one app component, `TagLink` (`components/TagLink.tsx`, a `NumLink`-style `Link` with `data-tag="<kind>"`; it is not a jimbo-ui component and renders no styles of its own). It's used in:
- TAGS (all of it), the per-track styles and differs, LIBRARY's track moods, the proposals' tag names (the row's count keeps linking to its albums), the Ask box's styles (beside the nearest-tracks link);
- the playlist lines (a condition's value: a `ConditionGroup` chip's `label` is a ReactNode, so a style, genre or family condition's value is a `TagLink`);
- the facets above.

LIBRARY's album, artist and track pages gain a "Tags" line (the album's tags, the artist's top tags by albums, the track's tags by jimbo-dj's per-track rule), each a `TagLink`.

**API:** `GET /api/tags/tag/{key}` (T23) gains `related`. `GET /api/tags/style/{name}`, `/api/tags/mood/{name}` and `/api/tags/spelling/{raw}` answer in the same shape: `tag` (key, name, kind), `numbers` (each a metric id with params and value, so each opens a number page: `tags.albums?tag=…`, `tags.tracks?tag=…`, `tags.plays?tag=…`), `rules`, and `related`.

**The page, top to bottom:** where the tag sits (ladders, children, movement: T23's parts, kept), how it got its name (spellings and rules: kept), its numbers (kept, now opening number pages), then **Related**, in this order:

1. **Neighbours on the ladder:** its parents, its children, and its siblings (the other children of its nearest parent), each ranked by albums carrying it, most first, ties by name. Siblings are capped at 12, with "All N" opening the parent's page. Shown as `LinkChips`, each with its albums as the sub label.
2. **Its movement:** the other tags in the same movement (`movements.json`), as T23 shows it, now as `LinkChips`.
3. **Tagged together:** the tags carried by the same albums. The score is the cosine of the two tags' album sets, `shared / √(albums_a × albums_b)`.
   - Only pairs with at least 3 shared albums count.
   - Its own ladder parents and children are left out, because part 1 shows them.
   - The top 12 are listed, ranked by score, then by shared albums.
   - Each shows "N albums together". That count is a number (`tags.together?tag=a&also=b`), opening the albums carrying both: a new `also` filter on `/api/tags/albums`.
   - For moods and styles, "together" is over tracks, not albums, with the same rule.
4. **Artists:** the top 10 artists by counted plays of the tag's tracks (HISTORY's rule, as the tag's plays count them), then the top 10 by albums carrying the tag. Each count opens its number page (`history.plays?tag=…&artist=…`, `tags.albums?tag=…&artist=…`).
5. **Albums:** the top 10 albums carrying the tag, by counted plays, each with its plays as a number.
6. **Playlists:** traqfreq's saved playlists that touch the tag, each with how it touches it:
   - **names it:** a condition in its tree names the tag, or names a style that names it;
   - **reaches it:** its line reaches the tag by T26's movements;
   - **holds it:** at least 10% of its current tracks carry the tag (the share is a number, opening those tracks).
   Ranked in that order, then by share.
7. **Periods:** counted plays of the tag's tracks per year, as a `BarChart`. Each bar is `history.plays?tag=…&period=YYYY`, which needs a new `tag` filter on `/api/history/listens`, counted with the Top genres rule. Below the chart: the first play, the busiest month, and the share of all plays in its best year. Each is a link to its period or number page.

**Every relation comes from data traqfreq already reads.** The sources are the ladder and the tag rules (P4), `movements.json`, albums' and tracks' Plex genres, the analysis copy's styles and moods, HISTORY's counted plays, the saved playlists and their trees (P5/P6), and T26's reach. There are no paid APIs and no outside calls. MusicBrainz genres stay where T31 shows them, as facts of an album; they aren't relations. "Sounds like" neighbours (by the analysis vectors) are left to DISCOVER (P7). Each relation's rule is in `tagpages.RULES` (`neighbours`, `together`, `artists`, `albums`, `playlists`, `periods`) and is shown under its part.

**Performance.** The related parts are cached in `traqfreq.sqlite` per data stamp, as the tag pages and the genre map are (`MAP_VERSION` is bumped). "Tagged together" is computed for all tags at once, in one pass over album tag sets. A tag page should answer in under 300 ms warm on the live data (T23's pages do). TX4 measures it on the dev data and records it.

## Related items on number pages, entity pages and periods
The same rules, from the other side:
- **A number's facets** are its related items (above).
- **LIBRARY's artist and album pages** gain "Tags" (above) and "Playlists" (saved playlists holding their tracks, by tracks held).
- **The period page** (Wrapped) gains "Tags" (the top 10 tags by counted plays in the period, each opening `history.plays?tag=…&period=…`) beside its top artists, songs and albums.

No new kinds of page are added for artists, albums or tracks. They already have pages (T11), and the crawl checks that every artist, album and track name links to its page (they nearly all do).

## jimbo-ui
jimbo-ui is binding (J1–J6). PX uses only jimbo-ui's components:
- `Page`, `PageHeader`, `SectionMark`, `Section`, `Part`, `Columns`;
- `StatTile` and `StatGrid`, `KeyValue`, `Note` (`blocks.tsx`), `Accordion` and `CodeBlock` for the query;
- `BarChart` with `to`, `RankedList`, `LinkChips` for neighbours and related tags;
- `TrackRow` and `EntityRow` for rows, `ConditionGroup` (a `TagLink` in a chip's label);
- `EmptyState` for a number with no rows.

`NumLink` and `TagLink` are app components (links with a kind), not UI components. They're listed under `components.local` in `jimbo-ui.json` (kind `domain`). No restyling.

What jimbo-ui may lack, found while writing this:
- `StatTile` can't carry `data-px` or say what it opens to a screen reader, as `NumLink`'s `of` does.
- `KeyValue`'s value can't be a link with an `of`. It takes children, so this is likely fine.

If a TX session finds that a component can't do what a page needs, it opens a PR to ryanjpeterson/jimbo-ui and puts a copy in `web/src/components/jimbo-pending/` meanwhile (listed under `components.pending`), as T31d–T31f did. TX1 checks `registry/components.json` and `node scripts/inventory.mjs --json` in jimbo-ui first. Ryan releases jimbo-ui himself. No new shadcn component, and no other UI library.

## The crawl (gate check 1)
`web/src/test/px-crawl.test.tsx` (Vitest, jsdom, like every page test):
- **Routes:** every route in `route.ts`, each with the params its answers file uses. A new route without an entry in `px-routes.json` fails the test, so a new page can't be left out.
- **Answers:** the `*.answers.json` that the page tests use, generated from the fixture by `scripts/*_answers.py`. TX1 adds `scripts/numbers_answers.py` (number pages) and TX4 adds `scripts/tagpages_answers.py`.
- **Numbers:** after render, walk the text nodes. Each run of digits (with `,` `.` `%`) must be inside an `<a>` or carry a `data-px` kind from the list. Each `<a href>` inside the app must give a route that isn't Not found. Every number link's metric must be in `GET /api/numbers`, in the answers.
- **Tags:** every tag name, style, mood and spelling in the fixture's ladder answers that appears in a text node must be inside a `data-tag` link of its kind.
- **Known gaps:** `px-gaps.json` lists each page and number still to be done, so TX1–TX4 can land one module at a time. The test fails if a listed gap is fixed but still listed, or if a gap is found that isn't listed. TX5 empties it, and the gate needs it empty.
- **Writes `px-params.json`:** each metric and params pair seen, for check 2.

Check 2 runs in pytest (`tests/test_numbers.py`, on the fixture, each metric and params pair from `px-params.json`) and in `scripts/px_gate.py` on live data. There, each metric is checked with the params the live pages use: the script reads `GET /api/numbers`, asks each page's answer API that the registry names in `shown_on`, takes the params of each number link, and asks the number page.

Check 3 runs in pytest (`tests/test_tagpages.py`, every fixture tag of each kind) and in `scripts/px_gate.py` (every tag in the live ladder, every style and mood in use, every spelling, with a cap of 2,000 tags in one run, printed).

The script prints each check with its counts and the first 20 failures, and exits 0 only when all three pass. It reads only: GET over Tailscale, no browser.

## Sessions
One session = one 5-hour window = one branch (`claude/txN-<slug>`), from `main`.

- **TX1 The number page and HISTORY.**
  - `numbers.py` with the registry, rows, value, rule, periods and facets for the listen row kind;
  - `GET /api/numbers` and `GET /api/numbers/{id}`;
  - `app/numbers.ts` (`numHref`, `rowsToNumber`) and the number page (`NumberPage.tsx`, `/<module>/n/<metric>`);
  - `data-px` kinds in `NumLink`, the time helpers and the blocks;
  - every HISTORY page's numbers registered and linked: overview, Years with its recap tiles and trends, Wrapped, Top, Counted once, Compare, Imports with each import's listens through a new `import` filter on `/api/history/listens`;
  - period labels as links on HISTORY;
  - the crawl test with `px-routes.json` and `px-gaps.json` listing every other module's gaps;
  - `scripts/numbers_answers.py`.
  Check jimbo-ui's registry first.
- **TX2 LIBRARY and PLAYLISTS.**
  - LIBRARY's numbers registered and linked: overview with the by-source bars, the lists, the album, artist and track pages with Plex plays and the plays chart, Compare;
  - PLAYLISTS': the lines, the Junction, reach, ask, the bans and reasons lines, the switches' copies, the push preview, the log and the jobs;
  - facets for the track, album and artist row kinds;
  - the `elsewhere` pairs for plays;
  - the "Playlists" part on artist and album pages.
- **TX3 TAGS, SERVERS and SETUP.**
  - TAGS' numbers: the ladder summary, the per-track check, the proposals and their checks, the fix plan and batches, the files job;
  - SERVERS': identity, copies, matches, refreshes, the P3 gate;
  - SETUP's: the legacy summary, cut-overs, analyzer, jobs, log, backups;
  - every gate card's numbers;
  - the copy, match, run, import and backup row kinds;
  - the `rowless` metrics and their `why`.
- **TX4 Every tag a page.**
  - The four kinds and their pages and API (`style`, `mood`, `spelling`), `TagLink` everywhere, the "Tags" line on LIBRARY's pages;
  - the related parts on the tag page (neighbours, together, artists, albums, playlists, periods) with their rules, cached per data stamp;
  - the `tag` filter on listens and the `also` filter on tag albums;
  - "Tags" on the period page;
  - `scripts/tagpages_answers.py`, `tests/test_tagpages.py`, and the warm timing on the dev data.
- **TX5 The gate.**
  - `px-gaps.json` emptied, whatever is left linked;
  - `scripts/px_gate.py`, with check 2's live params read from the pages' answers;
  - a run on the dev data (`scripts/dev.py`), then Ryan's live run on the mini;
  - docs (jimbo-explain features and decisions), HANDOFF, deck.
  If TX1–TX4 leave more than one window's worth of gaps, TX5 takes the gaps and **TX6** the gate.

### Built in TX1 (2026-12-08)
- `numbers.py` with HISTORY's five metrics over `history.where`; the value from the HISTORY summary where a page shows the params, else the rows' total (`value_from`); `GET /api/numbers`, `GET /api/numbers/{id}`; `status=any` and `import` on `/api/history/listens`.
- `NumberPage.tsx`, `app/numbers.ts` (`numHref`, `numApi`, `historyNum`, `rowsToNumber`), `Px` kinds in `NumLink` (plus `rule`: a rule's text), every HISTORY number link to its number page, the overview's period labels, "About this number".
- The crawl over HISTORY and every number page; `px-routes.json` names each other route's session; `px-gaps.json` lists HISTORY's 165 remaining digits; `px-params.json` feeds `tests/test_numbers.py`.
- Not yet: Not found with the API's reason; `elsewhere` (TX2); the `tag` facet of listens (TX4).

### Built in TX2 (2026-12-09)
- LIBRARY's metrics in `numbers.py`: `library.tracks` (every filter of `/api/library/tracks`), `library.plays`, `.plex_plays`, `.hours`, `.size_gb`, `.source_plays` (sums over the tracks, `Metric.sum`), `library.albums`, `library.artists`, `library.listens` (an album's, artist's or track's, by source and year). The value from `library.stats` or the album, artist or track page where it shows those params; else the rows' count or sum.
- `library.track_where`, `entities.list_base`, `entities.plays_rows`: each row kind's filters in one place. New filters `track`, `decade`, `artist` (tracks), `artist_key`, `decade` (albums), `year` (listens).
- Facets: track (artist, album, decade), album (artist, decade), listen of LIBRARY (source; years as periods). `elsewhere` pairs for plays (`numbers.ELSEWHERE`): HISTORY's and LIBRARY's plays, plays_of and Plex's count, a track's Plex plays and its listens, an album's or artist's plays and its listens, an artist's listens and HISTORY's plays by name, a line's count and what it got.
- PLAYLISTS: `library.playlist_tracks` (a saved playlist's line: count, got, available, banned, picked, total) and `library.playlist_copies` (a switch's copies, missing).
- `NumberPage`'s rows part per row kind (listen, track, album, artist); "About this number" on LIBRARY's and the saved playlists' rows pages.
- The crawl over LIBRARY's routes and number pages; 201 LIBRARY gaps listed.
- Not yet: number pages for the Junction's URL trees, reach and Ask (multi-valued `b` params); the bans line, push preview, log and jobs counts; the facets track→tag, server, playlist and artist→tag; "Playlists" on artist and album pages.

### Built in TX3 (2026-12-09)
- TAGS' metrics: `tags.albums` (a tag's albums carrying it, under it, missing it or by the analyzer's styles; new filters `artist_key` and `decade` on `/api/tags/albums`), `tags.artists`, `tags.tracks` and `tags.plays` (a sum over the tracks; new filters `artist_key` and `album_key` on `/api/tags/tracks`), `tags.tags` (the ladder summary's lists, `show` and `broad`), `tags.proposals` (the inbox's albums by `group` and `value`). The value from the cached ladder or inbox where the page shows it.
- SETUP's metrics: `setup.copies` and the distinct `setup.files`, `setup.songs`, `setup.match_keys` over the same copies (P3's identity), `setup.matches` (a pair's rows by tier, reason or the new `side`: both, left, right), `setup.runs` (the log, by `job` and `failed`; `/setup/log` now opens with them from its URL), `setup.table_rows` (jimbo-dj's tables, `rowless` with its `why`), `setup.compared` (the P1 and P2 gate cards' stored rows, all or `matches`). The value from the identity summary, the match report, the log, the legacy summary or the compare where the page shows it.
- One row builder per kind beside its endpoint: `tags.album_rows`, `tags.artist_rows`, `tags.shown`, `tagpages.track_rows`, `proposals.album_rows`, `identity.copy_rows`, `matching.match_rows`, `scheduler.run_where`. `answer` dispatches TAGS' and SETUP's metrics through `_ts_rows`; the number page lists their rows as lines (`rows.lines`: what it is, what it opens, its fact). `read_tags` and `read_setup` in `app.py`'s `number_page`.
- Facets: a tag's albums (artist, decade), its tracks (artist, album), the ladder's tags (broad tag), copies (issue), matches (server, tier, reason), runs (job, failed). The `elsewhere` pair "P3's copies per server": `setup.copies` ↔ each server's matched copies.
- Web: `tagAlbumsNum`, `tagArtistsNum`, `tagTracksNum`, `tagListNum`, `proposalsNum`, `copiesNumOf`, `matchesNum`, `runsNum`, `tableNum`, `comparedNum` and `rowsToNumber` for TAGS' and SETUP's rows pages; `tfParts` puts links inside a sentence. The ladder's numbers and summary, the list page's rows, the inbox's counts, a tag's tracks and plays, the SERVERS counts, sentences and bars, SETUP's measures and table rows, the P1 and P2 gate cards and the log's total open number pages; "About this number" on the tag albums, artists, tracks and list pages, the inbox's albums, the copies, the matches and the log.
- The crawl over TAGS' and SETUP's routes (except the map, an album's or track's tags and the tag page: TX4) and their 43 number pages; 154 digits on TAGS and SETUP are still outside a link (SETUP's cards: cut-overs, analyzer, jobs, backups, imports; the other gate cards' check lines; the servers' snapshot lines; the inbox's check), listed in `px-gaps.json`. A gate check's name is a `label` and its rule a `rule`, which took 11 from HISTORY's and LIBRARY's compare pages.
- Not yet: periods for runs; facets for the inbox's albums; the P3–P5 and cut-over gate cards' check counts; the analyzer's rate and a backup's table rows (rowless, not yet shown as numbers).

### Built in TX4 (2026-12-09)
- **The genre page grows `related`** (`tagpages.related`, cached per tag and data stamp in `traqfreq.sqlite` as `tags.tag:<key>`, `MAP_VERSION` 2): neighbours (parents, children, siblings by albums, capped at 12 with "All N"), its movements' other tags, tagged together (`together_index`: the cosine of every pair of album sets in one pass, at least 3 shared, its parents and children left out, top 12), artists by plays and by albums, albums by plays, saved playlists (names it, reaches it, holds it at ≥ 10%) and plays by year with the first play, the busiest month and the best year's share. Its numbers now open number pages (a zero too).
- **Styles, moods and spellings:** `GET /api/tags/style/{name}`, `/api/tags/mood/{name}` (`tagpages.sound_rows`: the live tracks keeping it, from Styles' `sound_genres` and `features.moods`; `also`, `artist_key`, `album_key`; kept together over tracks, artists, albums), `/api/tags/spelling/{raw}` (one that makes a tag answers `opens`, and the page goes to that tag at `#spelling-<n>`; a junk one lists its albums, artists and tracks and the rule that drops it) and `/api/tags/spelled` (its rows). Pages `/tags/style/<name>`, `/tags/mood/<name>`, `/tags/spelling/<raw>` (`TagsKinds.tsx`).
- **Numbers:** `tags.sound_tracks` and `tags.sound_plays` (one of `style`, `mood`; `also`, `artist_key`, `album_key`), `tags.spelling` (`raw`, `of`); `also` on `tags.albums` and `/api/tags/albums` ("N albums together"); `tag` on `/api/history/listens` and every HISTORY metric (`history.where`: the tracks carrying it by jimbo-dj's per-track rule, so `history.plays?tag=…` equals the tag page's plays; the rule names the tracks instead of listing their keys). A junk tag in use (a decade) now lists its albums and artists (`tags.node_of`), as its page shows them.
- **`TagLink`** (`components/TagLink.tsx`, `data-tag` = genre, style, mood or spelling): TAGS' ladder, list and gate card, the genre page, an album's and a track's tags, styles and junk spellings (T21), the inbox's suggestions and rule questions, LIBRARY's track moods, the Ask box's styles, a playlist line's style and mood conditions, the reach part's tags. LIBRARY's album, artist and track pages have a "Its tags" line (`tagpages.entity_tags`; an artist's count opens `tags.albums?tag=…&artist_key=…`).
- **The crawl** covers `/tags/map`, `/tags/album/:key`, `/tags/track/:key`, `/tags/tag/:tag` (black metal, metal, the junk 2010s), `/tags/style/:tag`, `/tags/mood/:tag`, `/tags/spelling/:tag`; the answers are in `numbers.answers.json` (`scripts/numbers_answers.py`, not a separate `tagpages_answers.py`). The new pages have no gap; the first crawl of the map, an album's and a track's tags (T21, T23) lists 33 more, and the tag page's two ladder labels; TAGS' total is 68.
- **Check 3 on the fixture** (`tests/test_tagpages.py`): every fixture genre, style, mood and spelling answers; each related item resolves and each count beside it equals its number (neighbours' albums, together's `also`, artists' and albums' plays and albums, every year's and the busiest month's plays, the best year's total).
- **Timing on the dev data** (2,000 sampled tracks, 298 tags): a tag page answers in 3–8 ms warm, 25–50 ms when built; a style or mood page 3–17 ms.
- **Not as written:** a style that names a tag in use keeps its own page (its tracks are its numbers' rows) with a link to that tag's Sound part, instead of opening the tag's page; artists' and albums' plays open `tags.plays?tag=…&artist_key=…` / `album_key=…` (the same rows as `history.plays?tag=…&artist=…`, through the tag's tracks); "N albums together" is `tags.albums?tag=…&also=…`, not a `tags.together` metric; "reaches it" means its conditions name another tag of the tag's movement (T26's movement stop), not a full reach run; `LinkChips` (neighbours, movements) can't carry `data-tag`.
- Not yet: "Tags" on the period page (Wrapped); the facets track→tag and artist→tag; periods for styles and moods; the crawl's own tag-name check (every tag name in a `data-tag` link); "Playlists" on artist and album pages (TX2's).

### Built in TX5 (2026-12-10)
- **`px-gaps.json` is empty** (546 → 0). Each number inside a sentence opens its number page (`tfParts`, `Parts`, the gate cards' `Tally`); a gate check's tally opens the page the check looks at; a count whose rows are listed on the same page opens an in-page anchor (`#imports-list`, `#check-<id>`, `#stored`, `#lines`, `#kind-…`, `#saved`, an artist's `#albums`, a tag's `#ladders` and `#below`, a movement's `#mov-<id>`). Zero counts link too, and every bar of a `BarChart` has its `to`.
- **Kinds, as TX1–TX4 used them:** rule texts `rule`; phase, cut-over and module names and the module marks (`T3`) `label`; schedules, levers, bans and switches' hints `setting`; stamps `date`; a row's own values `fact` (compare fields' two values, a run's or backup's counts, picked tracks' key and BPM, a snapshot's line, the analyzer's live tile); script names, URLs and copy ids `id`; charts without links (`TrendChart`, the line maps) and their legends `axis`; versions `version`; toggles that reveal rows `pager`.
- **HISTORY's aggregates without a metric of their own** (hours, artists, songs, new artists, days played, the average day) open the plays number page, whose facets and periods list them; artists and songs heard open Top. LIBRARY: "N with no bitrate" opens `library.tracks?bitrate=none` (a new read-only filter in `library.track_where`). HISTORY's heatmap answers its span (`start`, `end`) so a day opens `history.plays?start=&end=`.
- **The crawl is the gate's check 1:** it fails when `px-gaps.json` isn't empty or a route the crawl doesn't open has no reason (or waits on a TX session); it now opens the map home and search, and checks that every fixture tag name standing alone in a page is a link (headings and the current rung in bold are the page's own tag). Not crawled, each with its reason in `px-routes.json`: DISCOVER, MIXES, FETCH (P7 placeholders), Junction reach rows (the fixture's tree follows no tag, so no stop answers) and the Ask box's rows (need jimbodj-text and CLAP vectors).
- **`scripts/px_gate.py --url …`** (GET only, `tests/test_px_gate.py`): 1. the checkout's gap list empty, every uncrawled route with its reason, every `shown_on` page served; 2. every metric with the crawl's params (those whose rows are in the library: a 404, or a 400 "no …", counts as absent) and every period, facet and elsewhere link one level deep: answers, has a rule, adds up or says why it has no rows; 3. every ladder tag, every spelling and every style and mood the answers link to has a page (cap 2,000). **On the dev data (2,000 tracks): passed**, 17 pages, 4,341 number pages, 633 tag pages.
- Page tests read text split by links with `whole()` (`web/src/test/find.ts`: the innermost element whose shown text, screen-reader words left out, is the string).
- **Not as written:** check 2's live params are the crawl's and the number pages' own links, not read from every page's answer (the pages build their links in the web app); compare values, a backup's and a run's counts and the analyzer's tile are `fact` rather than rowless metrics; HISTORY's hours, artists, songs, new artists and days have no metric of their own yet; the servers gate's visible and hidden counts open the pair's rows page; the TAGS summary note's junk count is `rule`; the proposals' clean and fixable counts are `fact`; cut-over gate check lines shown only once a gate passes (not on the fixture) aren't crawled.
- Not yet: number pages for the Junction's URL trees, reach and Ask (multi-valued `b`); links on jimbo-ui's `TrendChart` (a jimbo-ui PR); Ryan's live run on the mini passed on 2026-12-10 (4,565 number pages, 1,219 tag pages; HANDOFF).

## Rules
- Read-only, as P0–P5 were: no count, rule or stored value changes; no writes anywhere. The legacy DB is opened only through `traqfreq.legacy.connect()`.
- One function per number. The registry calls the function the page's answer already calls, and never a second copy.
- Every new string goes in `web/src/copy/strings.json` (`px.*`). Rule texts come from the API, as the gate cards' do.
- Tests only on the fixture (`scripts/make_fixture.py`). Live and dev data only through `scripts/dev.py` and the gate script, never over SMB.
- Phone first (375 px): `LinkChips` wrap, a `RankedList` is one column, the query `CodeBlock` scrolls inside its card.
