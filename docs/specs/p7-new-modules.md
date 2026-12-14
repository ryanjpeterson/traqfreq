# P7: New modules — DISCOVER, the language loop, FETCH, MIXES (T45–T74)

Planned 2026-12-10, after PX's gate passed on live data. The deck says these modules' specs are on the Modules page of the build prompt doc (version 2026.11.16), but no copy of that doc is in this repo or on the laptop. Ryan chose (2026-12-10) to plan from the deck's summaries and jimbo-dj's code instead. **Where the build prompt doc says otherwise, it wins:** each module's first session reads it if Ryan supplies it, and corrects this spec.

The deck's summaries, and their session counts (from the build prompt's updates list):

| Module | Line | Sessions | Deck summary |
|---|---|---|---|
| DISCOVER | D4 | 4 | Wishlist, played not owned, missing tracks, neighbours. |
| Language loop | (on PLAYLISTS, L1) | 2 | Ollama drafts lines and movements from a prompt or era. |
| FETCH | F6 | 10 | Your slskd: quality order, best complete first, stalled downloads cleaned up. |
| MIXES | M5 | 14 | Beat grid, 32-bar phrases, key segues, rendered mixes, Mixxx export. |

**Order (Ryan, 2026-12-10: DISCOVER first).** Then the language loop (small, built on T28's Ask), FETCH (it fills DISCOVER's wishlist), then MIXES (the largest; it needs beat data the analyzer throws away today). Each module has its own gate, run on live data like P1–P5 and PX. Session numbers continue from T44.

## Rules for every P7 session
- **Product rules hold:** self-hosted, no paid APIs, every number has a page (PX: the crawl must stay green, `px-gaps.json` stays empty), every automatic change is logged with its reason and an undo (B1), nothing is written to Plex, Jellyfin, Navidrome, files or slskd without a preview and a confirm (B2), every playlist track says which line brought it (B3). Audio files are read-only. Nothing counts twice.
- **jimbo-dj is never changed.** Its code is vendored unchanged where traqfreq takes over a job, as in P6.
- **One writer at a time.** A table jimbo-dj still writes is copied into `library.sqlite` and switched off in jimbo-dj first (P6's cut-over pattern: `traqfreq-cutover copy …`, a count check, rollback, a switch-off check). jimbo-dj's `releases`, `journey` and `stats` jobs already stop with cut-over 6 (`JIMBODJ_SCHEDULER=off`); DISCOVER takes them over.
- **jimbo-ui is binding.** Each module page uses its section colour and `SectionMark`; whatever jimbo-ui lacks goes to `components/jimbo-pending` and a jimbo-ui PR. The map's dashed lines for D, M and F (L2) become solid when a module's switch is on.
- **Tests on the fixture only.** `scripts/make_fixture.py` grows the invented rows each module needs; outside services (MusicBrainz, Ollama, slskd, Mixxx) are stand-ins in tests, and tests block every real request.

## DISCOVER (D4): T45–T48

**What it is.** Where to go next from what you already play: new releases from the artists you play, what you've played but don't own, the tracks missing from albums you own part of, a wishlist that gathers all three, and neighbours (artists and tags that sound like, or are related to, what you play). It also takes over jimbo-dj's three leftover jobs and the caches DISCOVER reads.

**What jimbo-dj has (read at 6f3a641, `git show` only).**
- `releases.py`: new releases from artists with at least 3 plays (up to 2,000 followed), ranked by plays, from each artist's MusicBrainz page (`musicbrainz.artist_page`, cached in `mb_artist_pages`; names matched by `find_artist` into `mb_artist_names`), checked more often the more you play them. The `releases` job runs daily at 03:30. `GET /api/releases`, `POST /api/releases/run`.
- `journey.py`: phases, eras and firsts over the whole history, stored in `journey_events`, rebuilt after each import and by the `journey` job (04:30). `story.py`: one artist, album, song or style's dated moments. `GET /api/journey`.
- `pages.missing`: artists, albums and songs played but not in the library, most played first (`GET /api/history/missing`).
- `discover.py`: the album of the day and the library dig (`GET /api/discover`), which Home shows.
- `similar.more_like`: Radio, the sound neighbours of a seed by the vectors index.
- `stats.py` and the `stats` job: Home's pool and jimbo-dj's `statcache` rows that the P1 and P2 gates compared with.
- `setlists.py` and `setlist_cache` (setlist.fm, optional key): setlists to playlists. Not in the deck's summary; see the open questions.

**Not in jimbo-dj:** the wishlist, and missing tracks (albums you own part of). `mb_releases` (copied in cut-over 1) has each release's title, date, type and labels but no track list, so missing tracks needs a new cache of release track lists from MusicBrainz's free API, throttled as the enricher is.

**Sessions.**
- **T45 Cut-over 8, DISCOVER's caches, and its jobs.** Spec details for DISCOVER (this section, corrected by the build prompt doc if given). `traqfreq-cutover copy discover`: `mb_artist_pages`, `journey_events` and `setlist_cache` (when jimbo-dj has made them; `mb_artist_names` came with cut-over 1) and whatever the `stats` job writes (T45 reads `stats.py` to name it), with the count check, rollback and a switch-off check, as in P6. `releases.py`, `journey.py`, `story.py` and the MusicBrainz artist pages and name search (left over from T31) vendored unchanged; the `releases`, `journey` and `stats` jobs moved from "named for P7" to taken over on SETUP's scheduler, each logged in `runs`. The DISCOVER module switch on SETUP (off by default). On the fixture with a MusicBrainz stand-in.
- **T46 The DISCOVER page: new releases and the journey.** `/discover`: new releases ranked by your plays (out now, coming soon), each linking to its artist and its plays; the journey (phases, eras, firsts) and a story per artist, album, song and style, linked from LIBRARY's and TAGS' pages. Every number a PX link (new metrics in the registry, the crawl extended).
- **T47 Played not owned, missing tracks, the wishlist.** Played not owned (`pages.missing`, vendored) and missing tracks: owned albums against their MusicBrainz release's track list (a new throttled cache, `mb_release_tracks`, filled by a job; an album with no MusicBrainz match says so). The wishlist: traqfreq's own table in `library.sqlite`; add an artist, album or track from any of the three lists or a release, each add and remove logged with its reason and undone (B1). Nothing fetched yet: FETCH reads the wishlist.
- **T48 Neighbours, the album of the day, the gate.** Neighbours of an artist or a tag: by sound (`similar.more_like` and the vectors index, vendored), and by MusicBrainz relations where cached; each saying why it's there. The album of the day and the dig (`discover.py`, vendored), so Home can show them. The gate script `scripts/d_gate.py`.

**DISCOVER's gate** (`scripts/d_gate.py --url`, cards on DISCOVER and SETUP):
1. **The same as jimbo-dj on the copy day:** new releases and journey phases equal jimbo-dj's answers for the same data (run before jimbo-dj's scheduler is off, or against the copy's snapshot), as P1–P5 compared.
2. **A week of jobs:** `releases`, `journey` and `stats` ran each night on traqfreq's copy, each logged, none missed; jimbo-dj wrote none of the copied tables.
3. **Every number and wishlist change accounted for:** DISCOVER's numbers pass PX's checks; every wishlist add and remove is in the log with an undo that works.

### Built in T45
(`src/traqfreq/discover.py`, `modules.py`, `own.CUTOVERS["discover"]`, `scheduler.py`, `web/src/pages/Modules.tsx`; jimbo-dj read at **1d8a7cb**, its `main`, not 6f3a641.)
- **Vendored whole and unchanged at 1d8a7cb:** `releases.py`, `journey.py`, `story.py` (`src/traqfreq/vendor/`, each with `VENDORED_FROM` and jimbo-dj's docstring kept as a comment); MusicBrainz's artist pages block (`PAGE_SCHEMA` through `find_artist`, with `PAGE_REFRESH_DAYS`, `PAGE_VERSION`, `MAX_RELEASE_GROUPS`) appended to `vendor/musicbrainz.py`; `names`, `_summaries` and `_cached` appended to `vendor/history.py`.
- **Cut-over 8, `traqfreq-cutover copy discover --reason …`** ("DISCOVER's caches"; needs `plex`, cut-over 1, owned). `stats.py` read: the `stats` job writes only the `stats` table (jimbo-dj's statcache rows: `library.charts`, `library.stats`, `history.overview`, `history.wrapped`, `library.tags`, `home.pool`). Every table is optional, copied only when jimbo-dj has made it: `mb_artist_pages`, `journey_events`, `setlist_cache`, `stats`; `meta` key `journey_state`. Same mechanics as P6: one transaction, the rows checked both ways (EXCEPT), `cutover_log`, the reader's views. After the copy, `mb_artist_pages`, `mb_artist_names` and `journey_events` are made empty if jimbo-dj had none, so the jobs can write. `rollback discover` renames them `__rolled_back_<t>`. **Switch-off check:** a row in jimbo-dj newer than the copy (`fetched_at`, `updated_at`, `built_at` against `copied_at`) is named.
- **Caveat, not as written:** jimbo-dj has no switch for these writers. `MUSICBRAINZ=0` (since cut-over 1) keeps it off MusicBrainz and `JIMBODJ_SCHEDULER=off` (cut-over 6) stops the jobs, but `_warm` at start (`routes/work.py`) still rebuilds `stats` rows and the journey (`journey_events`, `journey_state`), opening its pages rebuilds `stats` rows, and an import's journey rebuild writes `journey_events`. After the copy jimbo-dj isn't restarted or opened, or the switch-off check names those rows; they are jimbo-dj's, not counted by traqfreq.
- **`stats` decision:** the copied `stats` rows stay as copied, the yardstick for the P1/P2 compare pages. traqfreq's `stats` job doesn't rewrite them: it rebuilds traqfreq's own summaries (`store.cached`: `history.summary`, `library.stats`, `tags.ladder`), says "N rebuilt" or "all current", and fails if one fails.
- **Jobs taken over** (`scheduler.TAKEN`, cut-over `discover`, `TRAQFREQ_DISCOVER_JOBS`, on by default; jimbo-dj's times): `releases` (03:30; `releases.refresh` on the job connection; refused while `TRAQFREQ_MUSICBRAINZ` is off; counts pages and names before and after), `journey` (04:30; `journey.update(force=True)` in the listening time zone), `stats`. Each needs a reason, `discover` and `plex` owned; otherwise refused and logged. Every outcome is a `runs` row with "Nothing to undo: …". The job connection is `library.sqlite` with jimbo-dj's file attached read-only as `jd` and TEMP views for what traqfreq doesn't own. `scheduler.P7` is empty; `MOVED` stays cut-over 6's eight jobs (its gate counts only those), `DISCOVER` names the three, `ORDER` is jimbo-dj's order of every taken job, then `backup`.
- **Module switch:** `modules` table (`library.sqlite`). For a switchable module (P7's: D for now) a row decides once set; without one `TRAQFREQ_MODULES` decides, as before; core modules (L, S) are always on. `POST /api/modules/{module}` `{on, reason}` (a letter or a name), a `module_switch` run with its undo; `GET /api/modules` lists each module with where its state comes from. On SETUP: the Modules card, a switch per switchable module, needing a reason. DISCOVER is off by default.
- **Tests:** `tests/test_discover.py` on the fixture (`make_fixture.py --discover`: an artist page, its discography, an error page, journey events and state, a setlist) with a MusicBrainz stand-in; real requests blocked.
- **Fixed in passing:** `cutovers.answers.json` had been stale since C1b (a `dedupe_order` run replaced the Last.fm import); it is regenerated, and the run is named "Plays recounted".

### Built in T46
(`src/traqfreq/discover_page.py`, `numbers.py` (module D), `app.py` (`/api/discover…`), `web/src/pages/Discover.tsx`, `web/src/app/discover.ts`, `web/src/components/StoryLink.tsx`; jimbo-dj read at **1d8a7cb**, `git show` only: `routes/library.py` `GET /api/releases`, `routes/history.py` `GET /api/journey`, `pages.py`'s `story` on the artist, album, song and style pages.)
- **Read-only, shown only while DISCOVER is on.** Every `/api/discover…` answer is 404 while the switch (T45) is off; the page, its stories and rows pages are gone from the app (L2). Its number pages (`/api/numbers/discover.*`) answer whatever the switch, as every number page does (the PX gate asks them). Before the caches exist they count nothing (0, adding up), so the gate passes on a library without them. Reads go through `own.reader` (DISCOVER's caches are jimbo-dj's until cut-over 8, traqfreq's after); nothing creates a table: before the caches exist each part says so (`ready`), and a story needs only the plays. "Today" is the listening time zone's, from `time.time()`.
- **`/discover`** (`GET /api/discover`): new releases as jimbo-dj's `GET /api/releases` (`releases.new_releases` and `status`, vendored): out now (120 days), coming soon (365 days ahead), already in your library (by release group or by artist and edition-free title); tiles for each list and the artists followed; matched, checked and due a check; the rules. Each release names its artist (the library's page, else the artist's story) and links the artist's plays (`discover.plays?artist=<norm>`, the same rows `artist_plays` counts). The journey as jimbo-dj's `GET /api/journey` (`journey.load`): tiles for phases, eras, firsts and happening now; each event opens the story it is about (an album or song outside the library: its artist's; a genre family: its own events), its "2 of 3" the thing's phases.
- **A story** (`/discover/story?<one subject>`, `GET /api/discover/story`): `artist_key` (a library artist, the listens LIBRARY's artist page counts), `artist` (a normalised name only in the history: every listen whose match key starts with it), `album_key` (its exact copies), `track` (every copy of the song, LIBRARY's song history), `style` (the live tracks keeping an analyzer style, as TAGS' style page chooses them). `story.moments` (vendored) over those listens and `journey.for_item`. Each moment opens its own plays: its day, month or year (`period`), or a streak's days (`start`, `end`); each moment's count is given so it can be checked against its number page. **Linked from** LIBRARY's artist, album and track pages and TAGS' style pages ("Its story", `StoryLink`), only while DISCOVER is on.
- **PX:** four metrics, module D, number pages at `/discover/n/<metric>`, rows pages at `/discover/rows/<metric>` (`GET /api/discover/rows/{name}`, paged): `discover.releases` (`list`, `artist`), `discover.followed` (`matched`, `checked`, `due`; the value is `releases.status`'s where the page shows it), `discover.events` (`event`, `scale`, `kind`, `key`, `ongoing`), `discover.plays` (one subject, and `period` or `start`/`end`). The crawl opens `/discover`, six stories, four rows pages and every DISCOVER number page in the answers; `px-gaps.json` stays empty. `numbers_answers.py` builds DISCOVER's answers on its own copy of the fixture with the caches (`build(discover=True)`), so every other answer stays as it was.
- **Not as written:** a phase's plays and share are its own row's values (`journey_events.plays`, `.share`, marked `fact`), not a number page of their own: the journey counts plays per week and a style's plays outside the library by the styles most of the artist's tracks have, so they are the journey's, not a filter of listens. The event opens its story, whose numbers all have pages. A release's title isn't a link until it's in the library (no MusicBrainz link: the app has no outside links).
- **jimbo-ui:** nothing new from jimbo-ui; blocks' `Line`, `Rows`, `Onward`, kit `StatTile`, `Section`, `KeyValue`, `Columns`. `StoryLink` is an app component (`components.local`, kind `domain`). jimbo-ui 0.19.0 is out (breaking); traqfreq stays on 0.18.3.
- **Fixture:** `build(discover=True)` now also has three more Plex plays of The Paper Lanterns (so the artist is followed: `MIN_PLAYS` 3), an edition release the library owns ("Low Tide Radio (Deluxe Edition)"), and four more journey events (an album binge, a song only in the history, a style era still going, a genre family's phase). Its extra plays are a later import, so that fixture's `history_version` is newer: the in-memory play caches (`history.cache_key`) never mix it with the plain fixture in one test run (T45's `_plays` helper bumps it too).
- **Tests:** `tests/test_discover_page.py` (16: the switch, nothing written, before the caches, the three lists, a release's plays, every moment's plays against its number page, a story's plays against LIBRARY's, refusals, rows pages), `test_numbers.py` checks DISCOVER's crawl params on the fixture with the caches, `web/src/pages/discover.test.tsx` (6), the crawl.

## The language loop: T49–T50

**What it is.** Ollama drafts a Junction tree from words ("late-night 90s trip hop, then into dub"): lines with their conditions, shares and order, or a movement from an era of the journey ("my 2019 post-rock era"). The draft is a preview on the Junction (T25), each line saying why the model chose it; you edit it and ask again (the loop); nothing is saved unless you save it (T37's save). With Ollama off, the page says so and nothing else changes.

**Built on:** T28's Ask box (typed parts, CLAP via jimbodj-text, Ollama when on), T25's Junction, T26's movements, and DISCOVER's journey (T46) for eras.
- **T49 Drafts from a prompt.** The model is given the ladder's tags, styles and the condition grammar (`rules.py`'s Shape), and must answer a tree that `rules.py` accepts; any condition naming a tag that isn't in the library is dropped and listed. Each line: its conditions, its count, why. Edit and redraft.
- **T50 Drafts from an era, and the gate.** Era to movement (rooted to roaming, T26's stops) from the journey's phase. Gate: a fixed list of prompts gives valid trees whose every line has tracks; nothing is saved unasked; with Ollama off the page answers and says why.

## FETCH (F6): T51–T60, outline

**What it is.** Getting what's on the wishlist through your slskd (jimbos-servarr, port 5030, downloading to `/Volumes/media/Downloads/Music`): search, pick the best complete copy by a quality order, download, watch, clean up stalled downloads, check what landed, and hand it to the library. Every slskd write (search, enqueue, cancel, remove) is previewed and confirmed or, when automatic, logged with its reason and undo (B1, B2).

Outline, to be specified in T51:
- **T51** Spec; slskd's API read-only (status, searches, transfers) behind a GET-only client; FETCH page showing slskd's downloads; the module switch.
- **T52** Search from a wishlist item; results grouped by user and folder; the quality order (format, bit depth, bitrate) and completeness against the MusicBrainz track list.
- **T53** The pick: best complete folder first, previewed and confirmed; the first slskd write (enqueue); cancel as its undo.
- **T54** Progress; stalled downloads (no bytes for a set time, queued too long) cleaned up with a reason, and the next-best folder tried.
- **T55** What landed, checked: track count, durations, tags against MusicBrainz; failures kept aside with the reason.
- **T56** Handing it to the library (see the open questions: where files go and who moves them); the wishlist item done when Plex has it.
- **T57** Automatic fetching for new releases (per-artist rules, opt-in), each fetch logged.
- **T58** FETCH's numbers and history (every fetch a row, PX links).
- **T59** Limits and politeness (slots, retries, bans), notifications if wanted (jimbo-notify).
- **T60** Gate: a week of fetches, each previewed or logged, nothing stalled past the limit, every landed album matched to its wishlist item and in the library.

## MIXES (M5): T61–T74, outline

**What it is.** DJ mixes from your library: a beat grid for each track, its 32-bar phrases, key-compatible segues, a planned mix with every transition explained (B3), the mix rendered to an audio file, and an export to Mixxx.

**The blocker:** jimbo-dj's analyzer finds the beat positions (`extract.py`: `bpm, _ticks, … = rhythm(...)`) and throws them away, and it runs on only the middle two minutes. jimbo-dj is never changed, so traqfreq needs its own beat pass. Which machine runs it, and with what, is T61's decision (see the open questions).

Outline, to be specified in T61:
- **T61** Spec; the beat pass decided; its queue beside the analyzer's.
- **T62–T63** The beat grid and downbeats for the whole track, checked against the analyzer's BPM; 32-bar phrases, intros and outros.
- **T64** Keys (Camelot) and which segues are compatible, with confidence.
- **T65** Transition scoring (tempo range, key, phrase alignment, energy) and the mix planner from a Junction tree or a playlist.
- **T66–T67** The MIXES page: a planned mix, each segue explained; cue points; a short preview of a segue.
- **T68–T69** Rendering: tempo-matched crossfades on phrase boundaries into a mixes folder (never touching the source files), as a scheduled job; deleting a render is its undo.
- **T70** Mixxx export (playlist or crate, beat grid and cues).
- **T71** Rendered mixes on the servers (pushed per the three switches, through T38's preview and push).
- **T72–T73** MIXES' numbers and history; tuning.
- **T74** Gate: a set of mixes planned and rendered, every segue explained, every render logged and removable, the Mixxx export opening in Mixxx.

## Open questions for Ryan
1. **The build prompt doc's Modules page.** Can you share it (a link or its text)? T45 corrects this spec from it; without it, the plan above stands.
2. **Setlists.** jimbo-dj's setlists-to-playlists (setlist.fm) isn't in the deck's summary. DISCOVER (T47) or PLAYLISTS, or left out?
3. **FETCH: where do downloads go?** slskd downloads to `/Volumes/media/Downloads/Music`. Who moves an album into the music folder Plex scans: traqfreq (a write to the library folder, which the rules keep read-only today), or you by hand, or another tool (beets, Lidarr)?
4. **MIXES: the beat pass.** Run it on the laptop's analyzer agent as a second traqfreq job, or on the mini? Any preferred library (essentia, as the analyzer uses; madmom; librosa)?
5. **MIXES: rendered mixes.** Where should they be written, and should they go to Plex as playlists or as files?
6. **Order after DISCOVER.** The plan says the language loop, then FETCH, then MIXES. Change it?
