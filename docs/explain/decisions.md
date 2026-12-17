# Decisions

## Log

### 2026-12-17 — Cut-over 4 needs pushes only to the servers in use
- **Context:** cut-over 4's gate wanted a mix switched on, and a job push every night, for Plex, Jellyfin and Navidrome. Ryan keeps Jellyfin and Navidrome as backups of Plex and never pushes playlists to them.
- **Decision:** a server is in use when a mix is switched on for it; the gate needs a job push every night to each server in use and at least one in use. One with no mix on shows as "not used". The rest of the gate (the jobs, only what a switch named, one push undone and redone) is unchanged.
- **Consequences:** switching a mix on for Jellyfin or Navidrome later makes that server count again, a week of pushes included.

### 2026-12-17 — Gates that can't pass are accepted by hand with a reason; every gate's answer is built hourly
- **Context:** with jimbo-dj frozen since 15 Dec, P5 (its script compares against a running jimbo-dj) and cut-over 7's laptop restore (the live P5 numbers move on after the 01:30 backup) can't pass, and cut-over 2 needs uploads of exports jimbo-dj never kept, though its plays came over with cut-over 1's copy. On live data asking every gate takes 7–60 s each, and SETUP asked all of them on every load.
- **Decision:** `traqfreq-cutover gate-record <gate> --reason … --accept` records a gate accepted without passing (P5 with its script's answer; c1–c7 and DISCOVER's with none); it counts for the P8 gate only while the gate doesn't pass by itself, and shows as accepted with the reason. Accepted on 16–17 Dec: P5, c7, c2. And a background thread (`gatecache.py`, `TRAQFREQ_GATE_CACHE`, on by default) asks every gate once an hour and keeps the answers in `traqfreq.sqlite`; the endpoints serve them (with `cached`) unless asked `?fresh=1`, which every gate script and the retirement do; a copy, rollback, gate record, restore or retirement clears them.
- **Alternatives:** relaxing each gate's checks (they'd stop saying what they check); restarting jimbo-dj for P5 (restarts P8's week); a cache built on read (the first load still waits a minute).
- **Consequences:** no gate is waived silently: each acceptance is a logged record with its reason, on SETUP's P8 card. SETUP's gate cards can be up to an hour old (their `checked_at` says when); decisions use fresh answers.

### 2026-12-16 — After the retirement, compose mounts nothing of jimbo-dj's when its two settings are empty
- **Context:** T75's retirement leaves `TRAQFREQ_LEGACY_DB` and the `/legacy:ro` mount in compose (ignored once retired). P8 ends with traqfreq running without them, and jimbo-dj's data folder is deleted last.
- **Decision (T76):** compose keeps its defaults (jimbo-dj's folder, its `jimbodj.sqlite`) while the two settings are unset, and `JIMBODJ_DATA_DIR=` / `TRAQFREQ_LEGACY_DB=` set empty in `.env` mount an empty `./data/no-legacy` and read nothing of jimbo-dj's. SETUP and SERVERS word their cards for after from a `retired` flag in their answers (`*.retired` copy). Checked by asking every URL the PX crawl opens before and after a retirement on the fixture: the same answers apart from those about jimbo-dj itself (cut-overs, the scheduler check, the log).
- **Why:** two explicit lines in `.env`, no compose edit on the mini, and unsetting them by mistake before the retirement fails loudly (503s with "TRAQFREQ_LEGACY_DB is not set") rather than silently.

### 2026-12-16 — Retiring jimbo-dj is a checked step with an undo; the gates freeze; the native programs stay
- **Context:** every jimbo-dj writer is traqfreq's now. P8 ends with traqfreq running with no `TRAQFREQ_LEGACY_DB` and jimbo-dj's last database kept as a final backup. But the cut-over gates and switch-off checks compare against jimbo-dj's file, one table traqfreq reads (`mb_related`) belongs to no cut-over, and P5's gate needs jimbo-dj running.
- **Decision (T75):** `traqfreq-cutover retire` is refused until the P8 gate passes (every cut-over owned, jimbo-dj's file unchanged 7 days with no `-shm`, every switch-off check clean, c1–c7 and DISCOVER's gates passing as the app answers them, P5 recorded by hand from its script's answer; nothing else can be recorded by hand, so no gate is waived). It archives jimbo-dj's file with SQLite's online backup into `backups/jimbodj-final-<day>/` (checked, sha256, outside the pruned day folders), copies `mb_related`, and stores every gate's answer and switch-off check in a `retirement` row in `library.sqlite`; afterwards the gates answer frozen, copy and rollback are refused, and the reading connection is `library.sqlite` alone (attached as `own` too). `unretire` undoes it. The native analyzer agent and jimbodj-text stay as they are: they run from jimbo-dj's venv and checkout, not its container, so only the container stops.
- **Alternatives:** dropping `TRAQFREQ_LEGACY_DB` with no step (the gates would error, the leftovers be lost, nothing recorded); keeping the gates live against the archive (they'd keep "checking" a file nothing writes); waivers by hand for any gate; moving the native programs into traqfreq (changes jimbo-dj's code).
- **Consequences:** P5 has to be run before jimbo-dj stops, or the week starts again after a one-off start; jimbo-dj's checkout, `.env` and venv stay on the mini for the agent and the text server; P8 sessions are T75–T77 (P7 keeps T45–T74).

### 2026-12-15 — Cut-over 1 is copied again rather than its check relaxed; a plex copy clears the dedupe mark
- **Context:** jimbo-dj's `sync` kept running for a week after cut-over 1's copy, so its switch-off check and the gate's numbers check can never pass, though traqfreq has every track and Plex play jimbo-dj saw.
- **Decision:** roll `plex` back and copy it again now that jimbo-dj is fully off, then sync at once; the week starts from the new copy. The plex copy now clears meta `dedupe_order`, so the first sync after any copy dedupes the play log by traqfreq's order (C1b).
- **Alternatives:** a command that re-stamps the switch-off check after showing jimbo-dj's new rows are all in traqfreq (listen ids diverged after the copy, so the gate's numbers check would need rewriting too); passing the gate by hand.
- **Consequences:** traqfreq's plex tables from 8–15 Dec are set aside (`…__rolled_back_<time>`), not lost; the first sync brings back newer Plex plays, album genres (the Fix's changes) and the order; MusicBrainz rows come back at the nightly sync.

### 2026-12-15 — jimbo-dj's idle file is opened immutable, the mount stays read-only
- **Context:** live, with jimbo-dj's scheduler off, a clean close of its last connection removed its WAL file's `-shm`, and SQLite can't open a WAL file `mode=ro` without one from a read-only folder: every traqfreq read of jimbo-dj failed.
- **Decision:** `legacy.connect` and `legacy.attach` add `immutable=1` when there's no `-shm` and the folder isn't writable (and retry once that way if `mode=ro` fails to open); otherwise plain `mode=ro` as before. No `-shm` means jimbo-dj has no connection open, so nothing is writing.
- **Alternatives:** mounting jimbo-dj's folder read-write (SQLite then makes `-shm` and `-wal` in jimbo-dj's folder, against "never write to it"); keeping jimbo-dj's file open from outside (a host process can't share `-shm` memory with the containers); changing jimbo-dj (never).
- **Consequences:** if jimbo-dj opens and writes during a long immutable read, that read may see a stale or inconsistent page; jimbo-dj writes only when opened now, and the gates' switch-off checks name any write it makes.

### 2026-12-14 — Neighbours from Radio and cached relations only; DISCOVER's gate counts release_tracks
- **Context:** T48 closes DISCOVER: neighbours of an artist or a tag "by sound and by MusicBrainz relations where cached", jimbo-dj's album of the day and dig "so Home can show them", and the module's gate with "a week of jobs".
- **Decision (T48):** sound neighbours are jimbo-dj's Radio (`similar.more_like`, vendored unchanged) grouped into artists and analyzer styles; a tag's neighbours are an analyzer style's. Relations are read only from what is cached (`mb_artist_pages` members and bands, jimbo-dj's `mb_related` through the reader); no new MusicBrainz requests or job. The album of the day and the dig are on `/discover`, since traqfreq's home is the map; `GET /api/discover/day` keeps jimbo-dj's `/api/discover` shape. The gate's week of jobs includes `release_tracks` with `releases`, `journey` and `stats`: it is DISCOVER's nightly job on the same copy.
- **Alternatives:** fetching MusicBrainz relations for every artist (new requests and a new cache for a side feature); a home page outside the map for the album of the day; leaving `release_tracks` out of the gate as T47's own addition.
- **Consequences:** relations are sparse until jimbo-dj or the enricher has cached pages; the Keep fresh job can now remake kept-fresh Radio playlists (it has `more_like`), as jimbo-dj does.

### 2026-12-14 — The wishlist is traqfreq's own, every change a logged row with its undo; missing tracks by release only
- **Context:** T47 adds what jimbo-dj never had: missing tracks (albums you own part of) and a wishlist gathering played not owned, missing tracks and new releases. `mb_releases` has no track lists, and every automatic or manual change must be logged with its reason and undo (B1).
- **Decision (T47):** a new cache `mb_release_tracks` in `library.sqlite`, filled by a scheduled `release_tracks` job (MusicBrainz's `release/<mbid>?inc=recordings`, the enricher's 1.1 s throttle, 50 minutes a run), running once `discover` is owned and MusicBrainz is on, as T45's jobs; albums are checked only by the release Plex gave them (`albums.mbid`), and one without says "no MusicBrainz match". The wishlist is two tables of traqfreq's (`wishlist`, `wishlist_log`): each item keyed by its normalised names so it's on once; every add, remove and undo needs a reason, is a `wishlist_log` row with the item before and after and a `wishlist` run, and an undo is refused once the item has moved on. Played not owned is jimbo-dj's `pages.missing`, vendored unchanged and held equal by a test.
- **Alternatives:** searching MusicBrainz for albums without an `mbid` (new lookups, guesses); storing the wishlist in `runs` alone (no current state to read); undoing by deleting the log row (loses the record).
- **Consequences:** nothing is fetched: FETCH (T51–) reads the wishlist. Missing tracks fills in over the first nights after cut-over 8 (50 minutes a run); until then albums say "not checked yet".

### 2026-12-14 — The DISCOVER page reads jimbo-dj's three modules as they are; its numbers aren't switched
- **Context:** T46 builds `/discover` on T45's copies: new releases, the journey and a story for each artist, album, song and style, from `releases.py`, `journey.py` and `story.py`, vendored unchanged. Every number must open its rows (PX), but jimbo-dj stores a phase's plays and a moment's share as numbers without their listens, and a release lives only on MusicBrainz.
- **Decision (T46):** the page is read-only and shown only while the DISCOVER switch is on; its four numbers (`discover.releases`, `.followed`, `.events`, `.plays`) answer either way, as LIBRARY's do, and before cut-over 8's caches they count nothing (0, adding up) while the page says the caches aren't made. A story's plays and each moment's are the same listens LIBRARY and TAGS pages count (`entities.plays_rows`, `tagpages.sound_rows`), narrowed to the moment's day, streak, month or year. A phase's stored plays and a moment's share stay jimbo-dj's, marked as facts with their rule. No outside link for a release (jimbo-ui has no outside-link control): its title opens the owned album, its artist the story.
- **Alternatives:** recounting a phase's plays here (a second rule beside jimbo-dj's, two numbers for one phase); gating the number pages on the switch (a PX link from LIBRARY would 404); 404 before the caches (the PX gate asks every number).
- **Consequences:** the DISCOVER fixture's three extra plays are a later import (a newer `history_version`), so the play caches never mix fixtures. Live after cut-over 8, with the switch on.

### 2026-12-14 — Cut-over 8 copies jimbo-dj's stats as a yardstick; DISCOVER switched in a table
- **Context:** T45 takes over jimbo-dj's `releases`, `journey` and `stats` jobs. Its `stats` job writes only the `stats` table: jimbo-dj's statcache rows, which the P1/P2 compare pages measure against. jimbo-dj has no switch for its other writers of these tables (`_warm` at start, its pages, an import's journey rebuild).
- **Decision (T45):** cut-over 8 copies `mb_artist_pages`, `journey_events`, `setlist_cache` and `stats` (each only when jimbo-dj has made it) by P6's mechanics. The copied `stats` rows stay as copied; traqfreq's `stats` job rebuilds traqfreq's own summaries instead. After the copy jimbo-dj isn't restarted or opened, and the switch-off check names any row it writes anyway. A module's switch is a row in `modules` (`library.sqlite`), set on SETUP with a reason and logged with an undo; without a row `TRAQFREQ_MODULES` decides, as before. DISCOVER is off by default. jimbo-dj read at 1d8a7cb, its `main`.
- **Alternatives:** running jimbo-dj's `stats.py` on the copy (two writers of one yardstick; traqfreq's pages never read those rows); leaving `stats` uncopied (the compare pages would keep reading a table jimbo-dj may still write); the switch in `.env` only (no reason, no log, a redeploy for each change).
- **Consequences:** traqfreq writes every DISCOVER cache once `discover` is owned. The P1/P2 yardstick is frozen at the copy. The live step comes after cut-over 6, and the HANDOFF steps say not to wake jimbo-dj after the copy.

### 2026-12-10 — P7 planned from the deck and jimbo-dj's code; DISCOVER first
- **Context:** the deck says P7's module specs are on the build prompt doc's Modules page, but no copy is in the repo or on the laptop.
- **Decision (Ryan):** plan from the deck's summaries (DISCOVER 4 sessions, language loop 2, FETCH 10, MIXES 14) and jimbo-dj's code (`docs/specs/p7-new-modules.md`); DISCOVER first. The build prompt doc wins where it differs, and each module's first session reads it if supplied.
- **Why:** DISCOVER takes over `releases`, `journey` and `stats`, which stop when cut-over 6 switches jimbo-dj's scheduler off; the language loop is small and builds on Ask; FETCH fills DISCOVER's wishlist; MIXES is the largest and needs a beat pass jimbo-dj's analyzer doesn't keep.
- **Alternatives:** waiting for the build prompt doc (blocks P7); MIXES first (blocked on the beat pass).
- **Consequences:** sessions T45–T74; DISCOVER and the language loop are detailed, FETCH and MIXES are outlines specified in T51 and T61. Open questions (setlists, where FETCH's downloads go, the beat pass, rendered mixes' home, order) are in the spec.

### 2026-12-10 — TX5: the gap list emptied by linking or marking each digit; the crawl and px_gate.py are the PX gate
- **Context:** 546 digits were still outside a link at the end of TX4, many of them counts with no metric of their own (hours, days, a backup's rows, compare values, a check's tally), and the spec asks for an empty list, not an exemption.
- **Decision:** each count links to the page that lists its rows: its number page where one exists, the page a gate check looks at for a check's tally, an in-page anchor where the rows are on the same page, and HISTORY's plays number (whose facets and periods list them) for hours, artists, songs and days. Digits that aren't counts carry the spec's `data-px` kinds (`fact` for a row's own values such as compare fields and run counts). The crawl fails on any gap, any uncrawled route without a reason and any tag name that isn't a link; `scripts/px_gate.py` runs the three checks on a live traqfreq (GET only), with check 2's params from the crawl and the number pages' own links.
- **Why:** no new metric means no second copy of any count, and the phase stays read-only; a per-digit kind keeps each exception visible in the code instead of a blanket list.
- **Alternatives:** new metrics for hours, days and compare values (more rows endpoints, out of a single window); a list of excused gaps (the spec rules it out); parsing every page's answer for live params (the links are built in the web app).
- **Consequences:** `px-gaps.json` is empty and stays so; the gate passed on the dev data. Compare values, runs' and backups' counts and HISTORY's aggregates can get metrics of their own later; the Junction's reach and Ask rows are the two uncrawled routes, each with its reason.

### 2026-12-08 — From August 2025 Last.fm only fills gaps; Plex is the source of truth
- **Context:** after C1b, 867 Last.fm plays from 2025-08-01 on still counted on their own (the dev snapshot), and 784 of them fell within 10 minutes of a Plex listen: the same play under another artist name (Return to Forever and Chick Corea, A.A.L and Nicolas Jaar), or a part play Plex didn't log. Ryan moved to Plex as his main platform in August 2025 and is moving away from Last.fm.
- **Decision (C1c):** from `sources.LASTFM_GAPS_FROM` (2025-08-01, UTC) a Last.fm listen counts only when no source ahead of it (Plex, Spotify, Apple Music) has a listen, counted or not, within `LASTFM_GAP_SECONDS` (3 h) either side. Otherwise it's `covered` (`dup_of` = `covered`, a marker, not a source), a fifth status on HISTORY with its own rows and number. `sources.dedupe` runs the vendored dedupe and then this rule; every caller uses it (the vendored modules' name rebound, files unchanged). Both values are in meta `dedupe_order`'s key, so changing either recounts once at the next sync. Cut-over 1's gate counts a copied listen set aside as covered as explained.
- **Why:** artist names differ between Plex and Last.fm too often for a song match to catch the same play; any listen on another platform within hours says the scrobble was that session. On the snapshot: 851 covered, 16 Last.fm plays left as real gaps.
- **Alternatives:** dropping Last.fm from that day entirely (loses the 16 real gaps); a narrower window (counts the part plays and the renamed songs twice).
- **Consequences:** plays from August 2025 on are Plex's, except where Plex has nothing for hours. The day and the window are two constants to change.

### 2026-12-08 — Plex first in the source order; Last.fm is history only
- **Context:** cut-over 1 went live on the mini on 2026-12-08. The first sync's Last.fm step was refused: Last.fm's `user.getrecenttracks` now needs a Pro subscription, which Ryan doesn't have, and traqfreq takes no paid APIs. jimbo-dj's order put Last.fm first as its source of truth.
- **Decision (C1b):** traqfreq's own order in `sources.PRIORITY`: Plex, Spotify, Apple Music, Last.fm, ListenBrainz (jimbo-dj's kept as `JIMBODJ_PRIORITY`). The vendored `dedupe` (file unchanged) reads it through its module global, set by `sources.use_order()`. The sync no longer reads Last.fm; its manual import stays on IMPORTS. `playlog.reorder` dedupes every listen again once, at the first sync after the order changes (meta `dedupe_order`), logged with the plays per source before and after. Cut-over 1's gate counts a copied play that moved between two sources the orders rank the other way as explained, and no longer checks Last.fm.
- **Why:** Plex is local and knows the library track exactly; Spotify and Apple Music are the historical exports (Spotify ahead: each play's own end time, against Apple's day summary); Last.fm fills the gaps from before them (the iTunes years mostly), uploaded as an export.
- **Alternatives:** keeping Last.fm first with its export only (a newer Plex play would lose to an old export's scrobble of it); an edited copy of `dedupe` (breaks "vendored unchanged").
- **Consequences:** plays per source move from Last.fm to Plex where both have a play; the total moves only where the two sources' windows differ. Nothing is added or deleted, and the order can be set back.

### 2026-12-09 — TX4: tag pages from the rows traqfreq already reads; related counts through the existing numbers
- **Context:** TX4 gives every kind of tag a page and related items. Each count beside a related item must equal its rows (gate check 3), and the spec named a few new metrics (`tags.together`, `history.plays?tag&artist`).
- **Decision:** reuse the numbers that already count those rows: "N albums together" is `tags.albums?tag=…&also=…`, an artist's or album's plays of a tag are `tags.plays?tag=…&artist_key=…|album_key=…`; only styles, moods and spellings get metrics of their own (`tags.sound_tracks`, `tags.sound_plays`, `tags.spelling`). HISTORY's listens take `tag` (the tracks carrying it by jimbo-dj's per-track rule) so the plays by year are HISTORY's own rows. "Tagged together" is worked out for every tag in one pass and kept with the Library; the genre page is cached per tag and data stamp. A style naming a tag keeps its own page (its tracks are its numbers' rows) and links to the tag's Sound part; "reaches it" is a playlist naming another tag of the movement. A junk tag in use lists its albums and artists, as its page shows them.
- **Consequences:** no second copy of any count; the junk tag's albums and artists rows answer where they were 404 before; TX5's gate script can check related counts against the same number pages.

### 2026-12-09 — TX3: TAGS' and SETUP's numbers through one row builder per kind; distinct counts as sums; jimbo-dj's raw tables rowless
- **Context:** TX3 added TAGS, SERVERS and SETUP. Their rows come from Python lists (the ladder, the inbox, the identity, the matches) and from traqfreq's own log, not one SQL query; SERVERS shows counts of distinct files, songs and match keys whose rows page lists copies; SETUP shows jimbo-dj's raw table counts, whose rows traqfreq doesn't serve; the gate cards show counts of compared rows.
- **Decision:** each row kind gets one builder beside its rows endpoint (`tags.album_rows`, `tags.artist_rows`, `tags.shown`, `tagpages.track_rows`, `proposals.album_rows`, `identity.copy_rows`, `matching.match_rows`, `scheduler.run_where`), used by the endpoint and the number page; `answer` dispatches T and S metrics to one function per kind (`_ts_rows`). A count of distinct keys over copies is a metric of its own over the same rows (`setup.files`, `.songs`, `.match_keys`, `Metric.sum` naming the key), so its rows page stays the copies. jimbo-dj's table counts are `rowless` (`setup.table_rows`, with `why`); the P1 and P2 cards' stored rows are `setup.compared`, rows from the compare answer. The value is the page's own from the cached answer the page reads (`Ctx.cached`). New read-only filters: `artist_key`, `decade` (tag albums), `artist_key`, `album_key` (tag tracks), `side` (matches). The pair "P3's copies per server" is hand-written in `ELSEWHERE`, shown only when the server's snapshot is there.
- **Alternatives:** a SQL `where` for every row kind (the ladder and the matches are built in Python, not queried); one copies metric with a `distinct` param (one metric's unit would change with a param); serving jimbo-dj's raw tables as rows (no page reads them that way).
- **Consequences:** every TAGS and SETUP number equals its rows on the fixture, checked for 33 param sets. The crawl walks TAGS' and SETUP's routes (not the tag pages: TX4) and 43 number pages; 154 TAGS and SETUP digits are still outside a link, mostly SETUP's cards and the gate cards' check lines (TX5).

### 2026-12-09 — TX2: LIBRARY's numbers are counts or sums over their rows; one filter builder per row kind; a saved playlist's numbers only
- **Context:** TX2 added LIBRARY and PLAYLISTS. LIBRARY's pages show counts of tracks, but also sums over them (plays_of, Plex's view_count, hours, GB, one source's listens), and an artist page's tracks include its songs on other people's albums, which no tracks filter could list. The Junction's numbers belong to a tree carried in the URL as repeated `b` params.
- **Decision:** a LIBRARY metric is a count of its rows or a sum over them (`Metric.sum`); the number page's rows give `total` (rows) and `sum`, and `adds_up` compares the value with whichever counts. Its value is the page's own (`library.stats`, the album, artist or track page) where a page shows those params, else its rows'. `library.track_where`, `entities.list_base` and `entities.plays_rows` are the one place each row kind's filters become SQL or rows, used by the rows pages and the number pages. New filters, all read-only: `track`, `decade` (the album's year as the list shows it) and `artist` (an artist page's tracks, pages._library_of) on `/api/library/tracks`; `artist_key` and `decade` on `/api/library/albums`; `year` on `/api/library/plays`. Elsewhere pairs are written by hand in `numbers.ELSEWHERE`, shown only when both numbers answer. PLAYLISTS: only a saved playlist's numbers (`library.playlist_tracks`, `library.playlist_copies`) get pages; the Junction keeps linking to its rows pages.
- **Alternatives:** one metric per stats key (dozens of metrics with the same rows); listing an artist's tracks by `artist_key` only (the page's count wouldn't equal its rows); number pages for URL trees now (needs multi-valued params through the registry: left for TX5).
- **Consequences:** every LIBRARY number equals its rows on the fixture, checked for 60 param sets. The crawl walks LIBRARY's routes and 50 LIBRARY number pages; 201 LIBRARY digits are still outside a link (shares, rule hints, the compare page, the Junction's drawing and levers, the playlist cards), listed in `px-gaps.json`. Facets left: a track's tag (TX4), server and playlist; an artist's tag (TX4).

### 2026-12-08 — TX1: a number's value comes from its page, or else from its rows; one filter builder; a `rule` kind
- **Context:** TX1 built the registry for HISTORY. The spec says the registry calls the function the page's answer already calls, but most params (an artist in a month, an hour) are shown by no page's answer, and the rows, the bars over time and the facets each need the same SQL.
- **Decision:** a metric's value is taken from the cached HISTORY summary where a page shows those params (none, a source, a year, a period, a top artist, matched), and is otherwise its rows' total (`value_from: "rows"`); `adds_up` compares the two. `history.where` is now the one place HISTORY's filters become SQL, used by the rows page and by the periods and facets of a number page. The crawl accepts a `rule` kind beside the spec's list: a rule's text ("counted = 1", "under 30 s") is words about a number, not one. A track list's digits are `fact`, a page title's `label`. Number pages carry `name` (display only, as the rows page does).
- **Alternatives:** a value function per param combination (a second way to count); a GROUP BY per facet in SQL (Names' one name per artist is Python, as the summary does it).
- **Consequences:** every number page's value equals its rows by construction where no page shows it, and is checked where one does. HISTORY still has 165 digits outside a link, listed in `web/src/test/px-gaps.json` (hints and rule lines, Years' and Wrapped's tiles and charts, Compare, Counted once's checks, the imports' counts): TX5 takes them, unless TX2–TX4 leave room.

### 2026-12-04 — PX: one number registry over the existing rows functions; number pages beside the rows pages; related tags by shared albums
- **Context:** Ryan asked (2026-12-03) for every number and tag to open a page of its own with its rows, how it's counted, where else it turns up and related items. At 709c0ab about 40 `NumLink`s and jimbo-ui's linked tiles and charts open 18 rows pages; dozens of numbers (Years' recap, Wrapped's hours, every compare and SETUP count) and every tag outside TAGS are plain text, and T23's tag page has no related artists, albums, playlists or periods.
- **Decision (PX spec):** a registry (`numbers.py`) with one entry per metric that calls the value and rows functions the pages' answers already call, never a second copy, with the rule text the answers already carry; `GET /api/numbers/{id}` and a number page at `/<module>/n/<metric>?<the rows' filters>`; the 18 rows pages stay, each with a link back. Four kinds of tag (genre, style, mood, spelling), each with a page, all rendered through one `TagLink`. Related tags: ladder neighbours, the movement, and "tagged together" by the cosine of album sets (at least 3 shared albums); artists, albums, playlists and periods from HISTORY's counted plays, saved playlists and T26's reach. Nothing paid, nothing outside. A number is an aggregate over rows; dates, ranks, versions, settings and one row's own facts carry a `data-px` kind. Gate: a Vitest crawl of every route on its answers file, every number's value equal to its rows, every tag's page answering.
- **Alternatives:** replacing the rows pages with number pages (breaks every link and test since T5); computing each number again in the registry (two answers that could disagree); related tags by the analysis vectors (DISCOVER's job, P7); a headless browser crawl on the mini (no browser on the server; the answers files already cover every page).
- **Consequences:** "every number can show its rows" becomes a test; a new page or number without a link fails CI. PX is read-only and can be built while the cut-overs' live weeks run.

### 2026-12-04 — Backups made by traqfreq with SQLite's online backup, checked in the same transaction; jimbo-backup copies only the backups
- **Context:** cut-over 7 (T44): once jimbo-dj is off, `library.sqlite` holds data that exists nowhere else. jimbo-backup mirrors folders with rsync on its own schedule (03:00), with `before_sync` hooks (Immich's dumps its database). An rsync of a live WAL database isn't a consistent copy, and jimbo-dj's database broke once from a checkpoint by another host.
- **Decision (T44):** traqfreq backs itself up: a job of its scheduler (`backup`, `TRAQFREQ_BACKUP`, 01:30, traqfreq's own with no cut-over, due once `library.sqlite` exists) makes SQLite's online backup of both files into `data/backups/<day>/`, copying inside one read transaction whose row counts are the "live file" the count check compares with, so the check is exact even while the app writes. Each copy is a closed rollback-journal file with a manifest (sha256, rows); it replaces that day's only once it checked. 7 daily, then 4 weekly (the newest per calendar week). jimbo-backup copies only `data/backups` through two job files kept in this repo (`deploy/jimbo-backup/`); their hook reads `latest.json` and marks the run failed when the last backup is missing, old or didn't check. The gate's restore runs on the laptop: the script downloads last night's backup over Tailscale (closed files, never SQLite over SMB), restores it into git-ignored `data/restore/`, runs a read-only traqfreq on it and compares the P1–P5 gate answers with the live ones by their numbers, then records the restore as a `runs` row the gate reads.
- **Alternatives:** a `before_sync` hook in jimbo-backup calling `sqlite3 .backup` (jimbo-backup would need the data folder and a SQLite client, and the check would live outside traqfreq); rsync of the live files (not consistent); a new registry kind in the scheduler for jobs without a cut-over (one optional `cutover` field was enough); computing P1–P5 at backup time (P3 calls the servers at 01:30, P5 needs jimbo-dj).
- **Consequences:** every night has a checked, restorable copy on the mini and, by 03:00, on the backup drives; the gate proves a restore reproduces the P1–P5 numbers. The live numbers are read when the script runs, so it's run in the morning. P6's code is done.

### 2026-12-04 — One scheduler for every job, its switches in a `jobs` table; releases, journey and stats wait for P7
- **Context:** cut-over 6 (T42): until now three threads stood in for jimbo-dj's scheduler (the nightly sync, T39's playlist jobs, T41's file_tags read), each finding its last run in `runs` by its reason. jimbo-dj's scheduler (one thread, `meta.schedule` for on/off, `meta.schedule_last`, `JIMBODJ_SCHEDULER=off`) still owns `releases`, `journey` and `stats`.
- **Decision (T42; T43 folded in):** one thread (`traqfreq.scheduler`, `TRAQFREQ_SCHEDULER=off` stops it) runs every taken-over job in jimbo-dj's order and times, one at a time under one lock shared with Run now. traqfreq's `jobs` table (in `library.sqlite`) keeps each job's switch (on by default, as in jimbo-dj; set with a reason, logged in `runs` as `job_switch` with how to switch back) and its last scheduled start (`last_at`, written before the run so a crashing job isn't restarted in a loop); before T42's first run the last start still comes from `runs`, so the deploy neither repeats nor skips a run. A job is due only once its cut-over is owned. The old environment switches still turn a group off. The log page reads `runs` (offset paging, one job, only the failed). `releases`, `journey` and `stats` are named for P7: each writes a jimbo-dj cache or DISCOVER table (`releases` tables, `journey_events`, `stats`) traqfreq doesn't own. With `JIMBODJ_SCHEDULER=off`, jimbo-dj's new-releases check goes stale until P7; journey and stats are rebuilt by jimbo-dj when it starts and its data no longer changes, so nothing is lost. The gate reads jimbo-dj's `meta.schedule_last` (read-only) for a quiet week.
- **Alternatives:** keeping the three threads (three loops, three "last run" rules, no switches); storing switches in `meta` as jimbo-dj does (traqfreq's `meta` view carries jimbo-dj's keys); copying jimbo-dj's three cache tables now to run their jobs here (P7's scope; DISCOVER still reads them in jimbo-dj); leaving jimbo-dj's scheduler on for those three (the spec's gate is a week with it off).
- **Consequences:** every taken-over job has one place for its time, switch and last run; Run now from SETUP. Cut-over 6's live step is one line in jimbo-dj's `.env`; switching back is removing it. P7 takes the three leftover jobs with DISCOVER.

### 2026-12-03 — The files' genre tags only through a guarded writer on a read-write mount; the file_tags read on its own thread until T42
- **Context:** cut-over 5's second half (T41): jimbo-dj writes a file's genre tag for Fix in Plex with "the files too" (only where its music mount is read and write) and reads every file's genre tags nightly into `file_tags` (its `file_tags` job, 02:45). traqfreq's compose didn't mount the music at all. Audio files are read-only everywhere else.
- **Decision (T41):** jimbo-dj's `filetags.py` is vendored whole and unchanged; compose mounts the music at `/music/N` with jimbo-dj's own `MUSIC_DIR_N` and `MUSIC_MOUNT_MODE` (`ro` by default), so the tracks' paths match. A batch with the files too is previewed with each file's genres (as the last read saw them) and after, in the digest; apply is refused unless `MUSIC_MOUNT_MODE=rw`, `analysis` is owned (`retagged`), every file was read, and each file, read again, still holds what the preview saw. jimbo-dj's `tagwrite.apply` and `undo` then write through a guarded writer that allows only a previewed file with exactly the previewed genres (an undo: the logged before). Each undo records whether Plex (genres and lock) and the files read as before, which is what the gate checks. The `file_tags` read is jimbo-dj's `scan` on `library.sqlite`, on a thread of its own at jimbo-dj's time (`SCHEDULE_FILE_TAGS`) until T42, `TRAQFREQ_FILE_TAGS=off` to stop it, each run in `runs`; it refuses to run over an empty mount (jimbo-dj's scan would overwrite every row as "missing").
- **Alternatives:** running the read on the nightly thread after the sync (the nightly run waits for `plex`, and the read's own time is jimbo-dj's); on T39's playlist-jobs thread (it waits for `playlists`); writing the files in a later batch apart from Plex (two batches for one fix); trusting the mount alone (a mount left `rw` by mistake would write whatever jimbo-dj's code asked).
- **Consequences:** T42's scheduler takes over the read's thread. Files stay read-only unless Ryan sets `MUSIC_MOUNT_MODE=rw`; a jimbo-dj batch with files can be undone here then. Rollback undoes every batch, Plex and files, first, and is refused while a file batch stands on a read-only mount.

### 2026-12-03 — Fix in Plex goes through jimbo-dj's tagwrite over a client that can write only an album's genre field
- **Context:** cut-over 5 (T40) moves Fix in Plex, the one place traqfreq may change Plex metadata. jimbo-dj's `tagwrite.apply` and `undo` call plexapi's album (`fetchItem`, `addGenre`, `removeGenre`, `editTags`), and its tables `tag_edits` and `tag_file_edits` exist only once Fix in Plex has run.
- **Decision (T40):** the whole of `tagwrite.py` is vendored unchanged and run on `library.sqlite`, with `files=False` and a file reader and writer that refuse (files are T41). Plex is reached through `push_clients.PlexAlbumGenres`, a stand-in for the plexapi album that refuses any write but `PUT /library/sections/{id}/all` for one album it read as an album, with only genre fields. Apply needs the preview's digest. traqfreq's own `tag_log` keeps each batch's reason, digest and run beside jimbo-dj's `tag_edits`. The copy makes the two logs with jimbo-dj's schema when its database has none; the tags caches also key on `tag_edits` as the reading connection sees it.
- **Alternatives:** installing plexapi (a general client that can edit anything); writing `tag_edits` with a reason column (changes jimbo-dj's schema); undoing jimbo-dj's file batches album by album (would leave the files changed).
- **Consequences:** T41 adds the files (`MUSIC_MOUNT_MODE=rw`), the `file_tags` job and the gate; until then a jimbo-dj batch with files can't be undone here. Rollback undoes every batch traqfreq applied first.

### 2026-12-03 — The playlist jobs run beside the nightly thread until T42; stale clusters go through the same push
- **Context:** cut-over 4 (T39) moves jimbo-dj's six playlist jobs (daily, weekly, dig and this-day mixes, Keep fresh, re-clustering) to traqfreq's copy. traqfreq's scheduler and its tables are T42's. jimbo-dj also deletes cluster playlists it doesn't know in Plex, and "push clusters" turns new clusters on in Plex.
- **Decision (T39):** each job is jimbo-dj's code, vendored unchanged and run on `library.sqlite` with jimbo-dj's database attached read-only, then pushes what it saved through T38's preview and push (with that preview's digest) to the servers whose switch is on. Until T42 a thread beside the nightly one runs them at jimbo-dj's times (its `SCHEDULE_*` variables, TZ); a missed run runs once, counted from the later of the process start and the copy; `TRAQFREQ_PLAYLIST_JOBS=off` stops it. Stale clusters are marked stale, their switches turned off (logged) and the push takes them off; jimbo-dj's deletion of unknown Plex playlists is dropped and "push clusters" isn't carried over: the switches decide. Every run is logged with its playlist log ids and can be undone as a whole.
- **Alternatives:** waiting for T42's scheduler (cut-over 4's gate needs a week of scheduled runs now); deleting stale cluster playlists directly (bypasses the preview, the log and the switches); keeping jimbo-dj's Plex clean-up (it can delete a playlist traqfreq didn't make).
- **Consequences:** T42 takes these jobs into its scheduler and `jobs` table. Keep fresh refuses Radio, journey phases, New releases and the unfiltered library (they need jimbo-dj's live parts), named per playlist; a recluster's undo can't bring back runs older than the three `clusters.run` keeps. Re-clustering needs the `cluster` extra (umap-learn, scikit-learn), which the image installs.

### 2026-12-03 — Pushes are previewed with a digest and undone from the server's list; covers are re-uploaded once, later
- **Context:** cut-over 4's pushes (T38) write to three servers Ryan uses every day. Each must be previewed, logged and undoable, and never touch a playlist someone else made. jimbo-dj's Plex push also uploads covers and keeps their digests (`poster:<key>` in meta), which the copy left behind.
- **Decision (T38):** a push is two steps: the preview (found and missing from P3's matches, the server's list read now, what goes out) gives a digest, and the push is refused unless the plan still has that digest. The log keeps the server's own list before and after; the undo puts the before back and is refused once the server no longer reads as the push left it. Plex goes through jimbo-dj's `store.sync` unchanged over traqfreq's own stand-in for plexapi, which can write only under `/playlists`; Jellyfin and Navidrome have their own writers beside the GET-only readers. traqfreq uploads no covers: Plex keeps a playlist's poster when its list is replaced in place, and the digests stay behind because they belong to jimbo-dj's cover images; a later cover writer uploads each cover once.
- **Alternatives:** pushing straight from the switch (no preview to check against); undo by re-pushing the saved list before (misses edits made on the server, such as one in NaviBeat); copying the `poster:<key>` digests (they would only ever match jimbo-dj's renderer).
- **Consequences:** an edit made on a server shows in the next preview as "taken out" and is kept in the log; rollback undoes pushes newest first and refuses to hand back while one can't be undone (`--leave-pushes` hands back anyway). Covers on new playlists are Plex's own until a cover session.

### 2026-12-03 — traqfreq's three switches live in its own `playlist_servers`; Navidrome playlists are changed in place
- **Context:** cut-over 4 moves jimbo-dj's playlists. jimbo-dj has one switch per playlist (`in_plex`); Ryan wants three, each on its own (2026-11-24). NaviBeat, Ryan's Navidrome client, reads Navidrome's playlists over OpenSubsonic and keeps them offline by id.
- **Decision (T37):** `saved_playlists` and the rest are copied with jimbo-dj's schema, unchanged; the three switches are traqfreq's own table beside them, `playlist_servers`, made in the copy's transaction with one Plex row per playlist from jimbo-dj's `in_plex` and `plex_key` (so its emoji playlists in Plex are taken over as they are), and put aside by a rollback with them. Plex's switch also sets `in_plex` through jimbo-dj's own `set_in_plex`, so the copy still reads the way jimbo-dj's code expects. Saving from the Junction is jimbo-dj's Make a playlist for a tree (`store.save`, vendored). Every save and switch change is logged with its reason and undone newest first. For T38's Navidrome push: change a playlist in place (same id, `updatePlaylist`), push only songs Navidrome has, as Ryan's account, marked by the emoji title and its comment, in the saved order.
- **Alternatives:** columns for Jellyfin and Navidrome added to `saved_playlists` (breaks "jimbo-dj's schema, unchanged" and the copy's `EXCEPT` check); deleting and making a Navidrome playlist again on each push (NaviBeat would lose its downloads, pins and Home rows).
- **Consequences:** after the copy, nothing writes Never in mixes, and only the Junction saves, until later sessions add the rest; Ryan doesn't make, rename or delete playlists or change bans in jimbo-dj after its switch-off. Nothing is pushed until T38.

### 2026-12-03 — The agent is pointed at traqfreq by one line in jimbo-dj's .env, not by `--api`
- **Context:** the spec planned `--api http://localhost:4492` on the agent's launchd job, "the same install script, with the URL". Read at 1d8a7cb, `scripts/install-analyzer.sh` (through `install-schedule.sh`) takes no URL and writes the job with the agent alone, and the agent starts `jimbodj-analyze` with the settings' arguments, never `--api`.
- **Decision (T36):** both find the web app through jimbo-dj's `config.native_api_url()`: `JIMBODJ_API` from the environment or jimbo-dj's `.env`, else `http://localhost:4490`. So Ryan adds `JIMBODJ_API=http://localhost:4492` to jimbo-dj's `.env` and runs its install script again, unchanged (it restarts the agent). Nothing else in jimbo-dj reads the variable. SETUP shows the line and the command (`point_agent` in `GET /api/analysis/control`).
- **Alternatives:** `--api` added to the plist by hand (the agent would poll traqfreq while the analyzer it starts posted results to jimbo-dj, and the next run of the install script would drop it); a traqfreq copy of the install script (jimbo-dj's code is never edited, and two scripts would drift).
- **Consequences:** switching back is taking the line out and running the script again. Before `copy analysis` the agent's polls get 409 and it waits, so the line can go in first.

### 2026-12-03 — The analyzer's endpoints keep jimbo-dj's paths; embeddings are checked by length, not by content
- **Context:** cut-over 3 moves the analyzer's server side. The native agent and analyzer stay as they are (Ryan, 2026-11-27) and the copy holds about 600 MB of embeddings.
- **Decision (T35):** traqfreq serves jimbo-dj's `/api/analysis/…` paths, bodies and replies with its code vendored unchanged, so pointing the agent at traqfreq is the only change on the mini. The copy compares `embeddings` by `EXCEPT` on every column but `vec`, then rows and `SUM(length(vec))` per kind (`own._blob_check`). The people's calls (Start, Stop, settings, pause) need a reason, which jimbo-dj's didn't; the agent's 20-second polls aren't logged, but each nightly window, each ended run and each batch of results (with what each track had before) are.
- **Alternatives:** `EXCEPT` on the blobs (slow on 600 MB, and a blob can't differ without the copy being broken); new paths for traqfreq (a changed agent); logging every poll (thousands of rows a day).
- **Consequences:** a result replaces a track's older analysis, as in jimbo-dj, so the way back is to analyse again or roll the cut-over back; the gate explains every changed `analysis` row by a logged batch. The gate was built in T35, a session early.

### 2026-12-03 — Each upload is checked against its files during the import
- **Context:** cut-over 2's gate needs each source's counts to match the file, but upload files are deleted once imported (Spotify's and Apple's hold IP addresses).
- **Decision (T34):** `imports.file_check` runs inside the upload's import, before the files go: every row jimbo-dj's reader reads must be a listen by `_insert`'s rule, or too early, or Apple Music's day summary taken out, and the file's rows must equal the import's. The result is kept in the run's counts, where the gate reads it.
- **Alternatives:** keeping the files until the gate (holds personal data longer than jimbo-dj does); trusting the import's own `rows` and `added` (doesn't show a row that went missing).
- **Consequences:** an upload made before T34 has no file check; the gate asks for it to be uploaded again (it adds nothing twice).

### 2026-12-02 — ListenBrainz comes last in the priority order, as a traqfreq extension
- **Context:** cut-over 2 adds ListenBrainz, which jimbo-dj never had. "Nothing counts twice" rests on jimbo-dj's vendored `dedupe`, `PRIORITY` and `DEDUPE_SECONDS`, which are never edited.
- **Decision (T33):** `src/traqfreq/sources.py` extends them: ListenBrainz last, with Last.fm's 300 s window. The importer is traqfreq's own (`listenbrainz.py`), writing through the vendored `_insert`/`_finish_import` and `playlog._import`; it runs right after Last.fm in each sync.
- **Why:** ListenBrainz scrobbles the same plays as Last.fm, so it must lose to it; Plex, Spotify and Apple Music know more about a play (the track, the length played). Last with 300 s is also how the unchanged `dedupe` already handles a source it doesn't know, so the vendored code needs no change (a test holds the two together).
- **Alternatives:** right after Last.fm (it would win over Plex, which knows the library track exactly); an edited copy of `dedupe` (breaks "vendored unchanged").
- **Consequences:** a play only ListenBrainz has counts; a play it shares with any other source counts as that source's.

### 2026-12-02 — undo per import is a table beside `listens`, not a column in it
- **Context:** cut-over 2 needs an undo per import (spec: each listen carries its import id). `listens` is jimbo-dj's table, copied with its own schema so every vendored reader and the copy's row-by-row checks work unchanged.
- **Decision (T32):** traqfreq tables beside it in `library.sqlite`: `listens_import (listen_id, import_id)`, `import_aside` (an undone import's listens, and what an import took out) and `import_state`. Undo sets the listens aside instead of dropping them, so redo is exact; the `history_imports` row stays as jimbo-dj wrote it.
- **Consequences:** imports jimbo-dj made before the copy have no record and can't be undone exactly (they say so). Undoing an older import doesn't bring back plays a later import skipped because the older one had them; uploading the file again does.

### 2026-12-01 — traqfreq moves onto jimbo-ui before cut-over 2; local dev from jimbo-dj's own backup

- **Decision (Ryan):** move traqfreq onto jimbo-ui now (phase PU, T31b–T31f), before T32, keeping its name and subway theme; anything new goes into jimbo-ui by PR. The yellow stays as the Berlin look's accent plus a jimbo-ui option that fills the top bar with it; the seven line colours become jimbo-ui section colours (a new generic token set, C9) with square `SectionMark`s. For local dev, jimbo-dj's own `GET /api/backup` over Tailscale, sampled on the laptop (`scripts/dev.py`).
- **Why:** the screens P6 still adds (imports page, logs) are then built once, in jimbo-ui, and traqfreq looks like Ryan's other apps without losing a feature. jimbo-dj's backup is an online backup made by jimbo-dj itself on the mini, so no other host opens its live file (the 2026-11-10 SMB checkpoint breakage).
- **Alternatives:** after P6 (every new page built twice); keeping Berlin as an app-only theme (jimbo-ui is binding, J4); reading the DB over SMB (unsafe); a snapshot command in traqfreq's container plus an SMB file copy (more steps, same result).
- **Consequences:** jimbo-ui's rules win where they differ from Berlin's: no outlines (dark-mode MIXES and FETCH marks use a lighter shade instead), status as a tone and a word rather than a shape, yellow can't be an accent on a light page (C6), so Berlin is written dark (yellow accent) and mid (a yellow page). The old kit and jimbo-ui live side by side until T31f; `check.mjs` gains J (foundation as released, pending listed).

### 2026-12-01 — The play log and MusicBrainz stay jimbo-dj's code; the nightly run is on by default

- **Decision:** jimbo-dj's history imports (`import_lastfm_api`, `import_plex`, `_insert`, `dedupe`, `rematch`, `_finish_import`) and its MusicBrainz enricher are vendored unchanged, with `requests` as a dependency rather than an edited copy. Only `PlexServer.history` (GET only), `statcache.forget`, MusicBrainz's User-Agent and on/off switch are stand-ins. `playlog.py` hands them only `db.connect` (library.sqlite, once `plex` is owned) and logs each import with the listen ids it added. The nightly run (02:00 in TZ) is on by default, because every step refuses until the copy; the watcher stays off until Ryan turns it on after the first sync.
- **Why:** "Nothing counts twice" depends on jimbo-dj's exact dedupe and priority rules; the same code keeps the P1 numbers moving only by what's new. A default-on nightly run means the gate week starts the night after the copy without a second env change, and a missed night runs once, as jimbo-dj's scheduler does.
- **Alternatives:** rewriting the imports on httpx (drift from jimbo-dj's rows); editing the vendored copies to use httpx (no longer unchanged); the nightly run off by default (one more deploy step, easy to forget before the gate week).
- **Consequences:** tests block every real `requests` call and set `TRAQFREQ_MUSICBRAINZ=0`. The artist pages and name search (`mb_artist_pages`, `mb_artist_names` writes) stay P7's; with jimbo-dj's `MUSICBRAINZ=0` nobody writes `mb_artist_names` until then. An import's undo is written in its run; cut-over 2 builds the button.

### 2026-11-27 — The Plex sync stays jimbo-dj's code, behind traqfreq's checks

- **Decision:** jimbo-dj's sync and watcher are vendored unchanged; only plexapi's `PlexServer` (a GET-only httpx stand-in with the same attributes) and the db and config modules are stand-ins. `db.connect` opens only `library.sqlite` and refuses until the `plex` cut-over is owned. `plexsync.run` adds the rest: Plex settings from traqfreq's env, one sync at a time, a check that `TRAQFREQ_PLEX_PATH_MAP` gives every stored track jimbo-dj's local path, and a `runs` row per sync. The watcher is off unless `TRAQFREQ_WATCH=on`. The switch-off check compares jimbo-dj's side with the copy's stamp and names new rows, never merging them.
- **Why:** the same code writes the same rows, so the P2 numbers move only by what's new in Plex. A wrong path map would silently rewrite 54,000 `local_path`s that the analyzer and file tags read. Refusing in two places (the wrapper and `db.connect`) means neither the command nor the watcher can write before the copy.
- **Alternatives:** plexapi as a dependency (more surface than GET, a second way to reach Plex); rewriting the sync (risks drift from jimbo-dj's rows).
- **Consequences:** `watch_fingerprint` joins the `plex` cut-over's meta keys. Rows jimbo-dj writes after the copy are shown on SETUP and read again from their source by hand.

### 2026-11-27 — P6: tables move whole into library.sqlite, read through views

- **Decision:** each cut-over owns whole jimbo-dj tables (and some `meta` keys), copied once into `TRAQFREQ_DATA_DIR/library.sqlite` with jimbo-dj's own `CREATE` statements and checked in the same transaction: row counts, no row different either way, jimbo-dj's numbers, the owned `meta` keys. Pages read through one connection, jimbo-dj's database read-only with `library.sqlite` attached read-only and a TEMP VIEW per owned table. The order is Ryan's: Plex scan and play log, history imports, analyzer, playlists, Fix in Plex, jobs and log, backups. jimbodj-text and the native analyzer stay as they are.
- **Why:** jimbo-dj writes one table from several places (its nightly sync also imports Plex plays and Last.fm and starts the MusicBrainz lookups; `listens` is one deduped table for every source), so only whole tables keep one writer. The same schema keeps every vendored reader working unchanged; a view in `temp` shadows jimbo-dj's table without touching the 45 places that check `sqlite_master`. In jimbo-dj, switching off comes before the copy, so no write falls between them.
- **Alternatives:** a new schema of traqfreq's own (every reader rewritten at once); splitting `listens` by source (dedupe crosses sources); moving the analyzer and text server into traqfreq (about two more sessions, nothing gained).
- **Consequences:** a second file to back up (cut-over 7). Until the analyzer and playlists cut-overs, jimbo-dj's frozen library means new music isn't analysed or in its mixes. A rollback renames the tables aside and reads go back to jimbo-dj's copy at once.

### 2026-11-26 — The Ask box makes a line from the nearest tracks' styles

- **Decision:** words become a line three ways (`src/traqfreq/ask.py`). Typed `facet:value` parts are used as they are. The other words go to jimbo-dj's CLAP text server and are compared with every analysed track's CLAP vector, as jimbo-dj's prompt Radio does; up to three styles that cover the 100 nearest tracks become the line, an OR. A local Ollama, only when set, reads the words into the library's own styles, moods and decades and drops the rest.
- **Why:** jimbo-dj at 1d8a7cb sends a prompt to Radio (a ranked list), not to a line, and has no Ollama code yet (its Ollama spec is "on spec, not built"). A line made of styles is something the Junction, the gate's rules and every count already understand, so the words end in something counted, explained and opened like any other line. Ollama never decides on its own: its line is checked against the library and shown like the others.
- **Consequences:** numpy is a dependency. jimbodj-text's `/embed` and Ollama's `/api/chat` are POSTs from traqfreq that read nothing; the only POST to jimbo-dj is still the gate script's preview. The Ask box's field is LineLever's new `field` mode, since K1 allows no twelfth component.

### 2026-11-26 — The P5 gate: only the script asks jimbo-dj

- **Decision:** `scripts/p5_gate.py` is the only caller of jimbo-dj's `POST /api/rules/preview` and `GET /api/saved`. `GET /api/playlists/compare` and the gate card show traqfreq's side: the ten trees with their numbers, the kinds of condition they use, the saved list. The fixed trees in `p5_trees.json` are written as jimbo-dj's builder writes them, so their URL form gives the same tree. The script also runs against a traqfreq from before T28.
- **Why:** the spec keeps every non-GET call to jimbo-dj in one place that runs only when asked. A tree with a top-level OR came back from the URL form wrapped in an AND; the same tracks, but not the same tree, so it is stored the way the builder makes it.
- **Consequences:** the card can't say "passed" on its own; HANDOFF records each run. The first live run (2026-11-26) used the before-T28 path against the deployed T27, whose Junction is the same code, and passed.

### 2026-11-25 — The in:mix: scope keeps what jimbo-dj's index knows

- **Decision:** `mixes.latest` is vendored unchanged at T27, replacing T24's stand-in. A mix's tracks count toward `in:mix:` only when jimbo-dj's vectors index knows them: analysed at the current analyzer version, status ok, with features.
- **Why:** the stand-in kept every live track with an ok analysis at any version, so a track analysed at an old version counted in traqfreq and not in jimbo-dj. The gate compares the two, and only jimbo-dj's rule can pass it.
- **Consequences:** the fixture's daily mix gives the same tracks either way (its unanalysed track was already left out); a scratch copy with an old-version track in the mix tests the difference. On live data, `in:mix:` lines can shrink by the tracks waiting for re-analysis.

### 2026-11-25 — Why this track: every condition of its line, met or not

- **Decision:** each picked track carries, per condition and group of the line that brought it in, whether it meets it (`met`), counted as the line's count is. The page shows them as true or false ConditionChips under the line's AND, OR and NOT parts, with the transition from the track before (jimbo-dj's `flow.describe`). StationRow's why now takes chips as well as a sentence.
- **Why:** B3 asks every row to say why it is there. A NOT condition is shown as false, which is why the track is in, so the part's words (NOT: none of these) are shown beside the chips.
- **Consequences:** no new kit component. The transition has no score of its own: jimbo-dj's describe gives Camelot steps and the tempo gap only, and traqfreq shows just those.

### 2026-11-25 — Rooted to roaming widens only style conditions, and only as a preview

- **Decision:** a line follows the tag of each `style` condition it needs (in its `all` or `any` parts, not under a `not`). Four stops widen that condition: rooted (the tag alone, the line as it is), ladder (the tags under it), movement (the tags of each movement naming one of those) and roaming (their neighbours on the genre map, one rung up or down, broad tags left out). Each tag is counted the way jimbo-dj counts a `style` condition. The slider is read-only and every line sits at rooted.
- **Why:** style names and TAGS' tag keys are the same words, so the widened line is still counted by jimbo-dj's own rule, and nothing vendored changes. A broad tag would take its whole line. Widening a NOT would shrink the line. `genre` conditions are Discogs genres, which aren't on the ladder.
- **Consequences:** the Junction's answers and the P5 gate don't move (`reach.py` only reads). Following a tag for real would need jimbo-dj's lines to change, so it waits for P6 or later.

### 2026-11-24 — Playlists live under LIBRARY, and the P5 gate asks jimbo-dj's preview

- **Decision:** the Junction (jimbo-dj's branch builder, Library → Tracks) and the saved playlists are pages under LIBRARY, not a module of their own. The P5 gate compares traqfreq's tracks with jimbo-dj's `POST /api/rules/preview` for the same tree. That endpoint builds a playlist and saves nothing. Only `scripts/p5_gate.py` calls it.
- **Why:** in jimbo-dj the builder is part of Library, and its conditions are Library's chart bars. A playlist's tracks depend on plays that change every day, so jimbo-dj's stored tracks can't be the answer; its own builder, asked now, can.
- **Consequences:** the three switches (Plex, Jellyfin, Navidrome) are read-only until P6. Jellyfin and Navidrome show as off because jimbo-dj has nowhere to keep them.

### 2026-11-24 — Movements live in a data file and change nothing

- **Decision:** a movement is a named set of tags across broad tags, kept in `src/traqfreq/movements.json` in traqfreq's repo (five to start). Each tag runs through jimbo-dj's rules. Movements are shown on the genre map and on each tag's page, and they change no ladder and no count: every tag keeps its own broad tag and its own numbers.
- **Why:** jimbo-dj's hierarchy is one broad tag per tag, and the P4 gate is agreement with it. A scene that crosses broad tags (Blackgaze: black metal and shoegaze) can only sit beside the ladder, not in it.
- **Alternatives:** movements as extra parents on the ladder (this would break check 1); movements in traqfreq's database, edited from a page (a write path in a read-only phase).
- **Consequences:** a change to the file needs a commit and a version bump. A movement's tags not in use are shown as such.

### 2026-11-24 — The P4 gate script reads the three checks' own endpoints

- **Decision:** `scripts/p4_gate.py` GETs `/api/tags/ladder`, `/api/tags/tracks/check` and `/api/tags/proposals` and judges them with `tags_gate.py`, which imports nothing else of traqfreq. `GET /api/tags/compare` runs the same code on the same answers for the gate card.
- **Why:** each check already has an endpoint and a page. Reading those endpoints means the gate runs against a traqfreq from before T23, and the gate can't disagree with the pages.
- **Alternatives:** one compare endpoint only, as in P3 (it can't run before the deploy).
- **Consequences:** check 3 stays strict (Ryan, 2026-11-24): a fresh stored row that differs fails, even when jimbo-dj's own background cache is the cause.

### 2026-11-24 — The proposals inbox shows jimbo-dj's proposals as jimbo-dj makes them, and labels traqfreq's own

- **Decision:** the inbox lists jimbo-dj's audit (issues with their fixes, suggestions, `proposed`) and Fix in Plex's preview through jimbo-dj's own code, vendored unchanged (`tagwrite.proposal`, `plan`, `Library.fixes`, `suggestions`), and adds traqfreq's own proposals beside them, labelled: a tag's missing ladder parents (below the broad tag, which is jimbo-dj's fix), and rule questions (a broad tag that rests on a word before the tag's last one). Nothing is applied, kept or sent; the inbox links to Fix in Plex in jimbo-dj.
- **Why:** P4 only reads, and the gate is agreement with jimbo-dj: showing its proposals through its own code keeps "before and after" exactly what Fix in Plex would do. traqfreq's ladder adds rungs jimbo-dj doesn't know, so their proposals are new, and must not pass as jimbo-dj's.
- **Alternatives:** accept buttons that queue changes for P6 (a store nobody reads yet, and a write path in a read-only phase); flag every tag whose name holds another broad tag's name (44 live, mostly jimbo-dj's deliberate choices like Punk Rock → Punk).
- **Consequences:** rule questions are narrow on purpose (live candidate: "Drill and Bass"); a ladder proposal can repeat one of jimbo-dj's suggestions (Death Metal on the fixture's Low Tide Radio), shown under both, labelled.

### 2026-11-24 — A track's tags are built from its sources, then checked against jimbo-dj's rule

- **Decision:** vendor jimbo-dj's `history._genre_tags` and `genres.Styles` unchanged, but build each track's tags in traqfreq from its own per-source breakdown (the album's Plex genres, then the track's, through the rules), and compare that with the vendored rule for every live track (gate check 2). The styles shown as kept are `Styles.sound_genres`, checked track by track.
- **Why:** the page has to show where each tag comes from, which jimbo-dj's rule doesn't say; building the tags from that breakdown and comparing keeps the page and jimbo-dj's rule from drifting apart.
- **Alternatives:** show only the vendored rule's answer (no sources); reimplement the strict test for styles (a second copy of jimbo-dj's code to keep in step).
- **Consequences:** the styles half of the check proves the plumbing (same tracks, same styles, same order), not an independent strict test; the P2 gate's `sound.genres` bars now come from the real styles and stay not compared.

### 2026-11-24 — The ladder adds rungs inside jimbo-dj's broad tags, never across them

- **Decision:** keep jimbo-dj's tag rules (tags.py, tag_rules.json, `genres.family`) vendored unchanged and build the ladder on them: a tag's parents are the nearest tags in use whose name is its head (leading words dropped, or one part of a hyphenated word kept), only under the same broad tag; with none, the broad tag. A head under another broad tag is shown, not made a rung.
- **Why:** P4's gate is agreement with jimbo-dj's tag rules: a broad tag's descendants must be exactly jimbo-dj's family, so the ladder can add depth (Metal → Black Metal → Atmospheric Black Metal) and shared parents (Death-Doom Metal under Death Metal and Doom Metal) without moving any tag to another family.
- **Alternatives:** a hand-written genre tree (a second set of rules to keep in step); MusicBrainz's genre relations (lookups traqfreq doesn't make); several broad tags per tag (contradicts jimbo-dj's Fix in Plex).
- **Consequences:** a few name heads are refused (Post-Punk isn't under Punk: it is Rock in jimbo-dj); tags whose names don't share words (Shoegaze, Blackgaze) meet only at the broad tag, until movements (T23) name them together.

### 2026-11-23 — A Navidrome read counts only when no scan ran during it

- **Decision:** read every song through `search3` page by page, with `getScanStatus` before and after; store the read only when no scan ran (not scanning, the same `lastScan` and `count`), no song came twice and the distinct songs are the scan's own `count`. Otherwise the refresh fails, says why, and keeps the snapshot before.
- **Why:** Subsonic's `search3` has no sort order to ask for, so a scan can shift the pages under the read (T17 found a torn read live on Jellyfin); a snapshot with songs twice or missing would match wrongly.
- **Alternatives:** one `getAlbum` per album (thousands of requests); store the torn read with a warning.
- **Consequences:** a refresh during a scan has to be pressed again; live, the scan's count equals the songs listed (52,985).

### 2026-11-23 — Jellyfin's items don't depend on a user; play counts come from one named user

- **Decision:** the reader lists every audio item through `/Items` with the API key, and reads play counts separately from one user (`TRAQFREQ_JELLYFIN_USER`, by name or ID) through `/Users/{id}/Items?Filters=IsPlayed`; without a user there are no play counts.
- **Why:** an API key belongs to no user, so its play counts would be nobody's; reading the items through a user would drop the libraries that user can't see.
- **Alternatives:** read everything through `/Users/{id}/Items`; require a user.
- **Consequences:** one more paged request when a user is set; SERVERS says whose plays they are, shown beside traqfreq's, never added.

### 2026-11-23 — Servers are read with GET only, never retried, refreshed by hand

- **Decision:** one `httpx` client whose only verb is GET, with a timeout, no retries and no redirects; a snapshot is refreshed only when someone presses Refresh on SETUP, one at a time per server, and every refresh is logged with its counts or the server's own message.
- **Why:** traqfreq must never write to a server (B2), a failed read should be seen rather than hidden by retries, and a redirect could carry the key elsewhere.
- **Alternatives:** a scheduled refresh (a job to watch before P6); retries with backoff.
- **Consequences:** snapshots age until someone refreshes them (the page shows the age); a flaky server needs a second press.

### 2026-11-23 — Matching never guesses, and Plex borrows MusicBrainz IDs

- **Decision:** a tier that finds two candidates, or one candidate two copies want, stops with `ambiguous`; every unmatched copy and item gets exactly one reason. Plex copies have no track MusicBrainz ID, so for the `mbid` tier a copy uses the IDs of the item its file matched on the other server. Navidrome's music folder is the folder its real paths share (Subsonic names none).
- **Why:** a wrong match is worse than a missing one (transparent, W3), and the reasons must add up to the unmatched count.
- **Alternatives:** best-of-several by score; asking MusicBrainz (no lookups in P3).
- **Consequences:** some songs stay unmatched until their tags are fixed; a Navidrome library in one artist folder needs its folder set (`TRAQFREQ_NAVIDROME_ROOTS`, T18).

### 2026-11-23 — The file is the anchor for one song across servers

- **Decision:** match a Plex copy to Jellyfin and Navidrome by its path below the music folder, then MusicBrainz ID, then tags; no fingerprints.
- **Why:** all three servers read the same music folder on the Mac mini; paths are exact and need no audio.
- **Alternatives:** fingerprints (open the files), fuzzy title matching (wrong matches).
- **Consequences:** Navidrome must report real paths; files outside the folders need the tag tier.

### 2026-11-22 — Count every source in LIBRARY, beside jimbo-dj's Plex-only numbers

- **Decision:** LIBRARY's play history counts Last.fm, Spotify and Apple Music too (`plays_of`, never the sum), and keeps jimbo-dj's Plex-only fields labelled for the gate.
- **Why:** Plex alone misses most listening.
- **Alternatives:** match jimbo-dj exactly and nothing more.
- **Consequences:** two sets of numbers on one page, each saying whose it is.

### 2026-11-22 — Vendor jimbo-dj's counting code unchanged

- **Decision:** copy jimbo-dj's pure functions into `src/traqfreq/vendor/` with `VENDORED_FROM`, never edit them, give stand-ins for its config.
- **Why:** numbers must equal jimbo-dj's until each cut-over; jimbo-dj's repo is private, so no git dependency.
- **Alternatives:** rewrite the counting; depend on jimbo-dj's package.
- **Consequences:** re-copy when jimbo-dj changes; the gates catch drift.

### 2026-11-27 — Sessions run in a laptop clone; push to GitHub and Forgejo together

- **Decision:** edit and commit in `~/Development/traqfreq`; push with jimbo-deploy's `push.sh` to GitHub and Forgejo at once; Forgejo is a normal repo, not a pull mirror; the server checkout only pulls and deploys.
- **Why:** the jimbo-deploy standard (one rule for every app); the mini has no Forgejo credentials, so commits from the server checkout couldn't reach both; no SMB quirks.
- **Alternatives:** keep working in the server checkout with Forgejo as a pull mirror.
- **Consequences:** a push fails if either side is down (see jimbo-deploy Failover); supersedes the 2026-11-22 decision below.

### 2026-11-22 — Sessions run in the server checkout over SMB (superseded 2026-11-27)

- **Decision:** work on the laptop in `/Volumes/jimbos-sloppydrive/traqfreq`, with node_modules and venvs in a scratch copy.
- **Why:** gates and deploys use the same checkout; cloud containers can't reach the Mac mini.
- **Consequences:** SMB quirks (renames sometimes fail, no `sed -i`).

### 2026-11-22 — Build beside jimbo-dj, read-only, one module at a time

- **Decision:** a new app on :4492 that reads jimbo-dj's database read-only, proves each module equal (a gate), then takes over its writes (P6).
- **Why:** jimbo-dj is in daily use and its database holds about 11 hours of analysis.
- **Alternatives:** redesign jimbo-dj in place.
- **Consequences:** one writer at a time; two apps running until P8.

### 2026-11-22 — Berlin · Gelb, eleven components

- **Decision:** the Berlin · Gelb direction (yellow chrome, square module badges, Fira Sans), only eleven kit components, tokens and copy in one file each.
- **Why:** chosen from ten directions; a small kit keeps pages consistent.
- **Alternatives:** jimbo-ui; the nine other directions (to ship as skins in P8).
- **Consequences:** traqfreq doesn't follow jimbo-ui; brand rules are checked in CI. *Superseded 2026-12-01 (PU): the kit and its rules went in T31f.*
