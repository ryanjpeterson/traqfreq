# P8: retire jimbo-dj

Written in T75 (2026-12-16), after every jimbo-dj writer was taken over (cut-overs 1, 3, 4, 5, 8 owned; 6 and 7
switched off in jimbo-dj; 2 has nothing to copy). P8 also names "the other nine directions as skins": that half waits
for later and isn't planned here.

**Session numbers:** P7 keeps T45–T74 for its modules (`README.md`), so P8's sessions are **T75–T77**.

## What "retired" means

jimbo-dj's container is stopped for good, and traqfreq no longer opens jimbo-dj's database at all: it runs with
`TRAQFREQ_LEGACY_DB` unset and jimbo-dj's data folder not mounted. jimbo-dj's last database is kept as a final backup
(`t29-cutovers.md`, cut-over 7: "jimbo-dj's last database is kept as a final backup when P8 retires it"). The two
jimbo-dj programs traqfreq still uses, the native analyzer agent and jimbodj-text, keep running (below).

Retiring is one checked, logged step, `traqfreq-cutover retire --reason …`, refused until P8's gate passes, with an undo.
Its state lives in traqfreq's own `library.sqlite` (table `retirement`), so it holds with or without the environment
variable and survives restarts and restores.

## Every place traqfreq reads jimbo-dj's database, and what happens to it

| Where | What it reads | Once retired |
|---|---|---|
| `TRAQFREQ_LEGACY_DB` (`settings.py`, compose: `/legacy/jimbodj.sqlite`, the `/legacy:ro` mount) | the path | Not needed: every reader goes through `own.reader`, which ignores it once retired. Unset it and drop the mount (Ryan, after the retirement). Still honoured while not retired. |
| `legacy.connect` / `legacy.attach` (the only ways in, `mode=ro`, `immutable=1` when idle) | jimbo-dj's file | Called only before retirement (copies, switch-off checks, gates) and by the retirement itself (the archive, the leftovers). Kept, unchanged: `unretire` and the archive need them. |
| `own.reader` (every page, every job's reading side) | jimbo-dj's file with a TEMP VIEW per owned table in front | **Changed:** once retired it opens `library.sqlite` alone, `mode=ro` + `query_only`, and attaches the same file as `own` so readers that name `own.<table>` still work. Every table a page reads is there under its own name: each cut-over's copy plus the leftovers. |
| Tables no cut-over owns | `mb_related` (jimbo-dj's related-artists cache; T48's neighbours read it as cached). Everything else traqfreq reads is owned (checked against every `CREATE TABLE` in jimbo-dj at 1d8a7cb). | **Copied at retirement** (`retire.LEFTOVERS`), checked like a cut-over's copy (count and EXCEPT both ways). Nothing writes it afterwards: a frozen cache, as it already was with jimbo-dj's releases job off. |
| `meta` keys | Every key traqfreq reads is owned by a cut-over. jimbo-dj's `schedule`/`schedule_last` (c6's "jimbo-dj's scheduler off" check), `poster:<key>` digests (never read) are not. | `jimbodj_schedule` answers `retired: true` and reads nothing. Nothing else needs them. |
| The jobs' write connections (`discover._job_con`, `playlist_jobs._job_con`) | `library.sqlite` with jimbo-dj attached as `jd` and a view for each table not in it | **Changed:** no `jd` once retired (everything is in `library.sqlite`). |
| Guards on `settings.legacy_db is None` (app's `read_legacy`, servers, analyzer reads, DISCOVER's jobs and state, playlist jobs) | – | **Changed:** they ask `own.can_read` (retired, or the file is there). |
| The switch-off checks (`own.switch_off`, `own.status`) | jimbo-dj's file now against each copy's stamp | **Frozen:** taken one last time by the retirement and stored in its record; `status` shows those, marked `frozen`. |
| The cut-over gates (`c1`–`c7`, `d_gate`) | jimbo-dj's frozen file (switch-off, numbers at the copy, DISCOVER's "same as jimbo-dj") | **Frozen:** each gate's answer as the app gave it at retirement is stored; afterwards `check()` returns it with `frozen: true` (`own.frozen_gate`), and the scripts print it. |
| `legacy.MEASURES`, `legacy.summary`, `/api/legacy/summary`, `/api/legacy/activity` (SETUP's "Legacy database" and "Last scan") | jimbo-dj's numbers counted its way, next to its stored `stats` | Read through `own.reader`: after retirement they count traqfreq's copies (same tables, same SQL) against the copied `stats` rows. The retirement checks the measures are equal just before and just after, and undoes itself if not. Their wording ("jimbo-dj's database") is T76's. |
| `own.copy`, `own.rollback` | jimbo-dj's file | **Refused** once retired (logged): there's no jimbo-dj to copy from or hand back to. `unretire` first. |
| `imports.timezone` (before plex is owned) | jimbo-dj's `history_tz` | Not reached: plex is owned. |
| The P1–P5 compare pages and gates (`history.compare`, `library_gate`, `servers_gate`, `tags_gate`, `playlists_gate`) | jimbo-dj's stored `stats` and its rows | Read through `own.reader`: they compare traqfreq against the `stats` rows cut-over 8 copied (jimbo-dj's last word). P5's live compare (`scripts/p5_gate.py`) needs jimbo-dj running and can't run after. |

## The P8 gate: "jimbo-dj off for a week"

`GET /api/retire/gate`, `scripts/p8_gate.py --url`, `traqfreq-cutover retire-gate`, and the card on SETUP. Read-only. Four checks:

1. **Every cut-over owned:** plex, analysis, playlists, tags, discover (`own.CUTOVERS`).
2. **jimbo-dj off for a week:** its database file (and `-wal`) unchanged for 7 days, and no `-shm` beside it. A running
   jimbo-dj keeps a connection open (so a `-shm`), and its start alone writes (`_warm` rebuilds `stats` and the
   journey), so a file untouched for a week with no `-shm` is a jimbo-dj that was off. Read from the file system only.
3. **Nothing missed:** every owned cut-over's switch-off check clean.
4. **Every gate passed:** c1–c7 and DISCOVER's (`d`), each asked through the app's own endpoint now (the answer the
   `scripts/cN_gate.py` print; a 409 is not passed); and **P5** (`scripts/p5_gate.py`, "same tracks as jimbo-dj"), which
   needs jimbo-dj running, from a pass **recorded by hand**: `traqfreq-cutover gate-record p5 --answer p5.json --reason …`
   with the script's `--json` output (passed only if it says `passed: true`; logged as a `gate_record` run). Only P5 can
   be recorded by hand: every other gate is checked by traqfreq itself, so none can be waived.

**Decided:** retiring is refused until this gate passes. Gates aren't waived: if one can't pass (c2 needs an upload of
each source), that's for Ryan to settle on the gate itself, not on P8.

**P5 accepted (2026-12-16):** run live on 16 Dec with jimbo-dj started for it, P5 didn't pass: saved playlists 85 of 85
the same, but no tree's tracks the same, since traqfreq's library and plays have moved on since jimbo-dj stopped
syncing on 15 Dec (and only drift further). Ryan decided to accept it: `traqfreq-cutover gate-record p5 --answer FILE
--reason … --accept` records the script's answer as it is (`passed` false) and `accepted`, which counts for the P8
gate and shows as "Accepted without passing" with the reason.

**c7 accepted (2026-12-17):** the laptop restore (`scripts/c7_gate.py`, run 17 Dec with the server's settings) matched
P1 to P4, but P5 differed by a few tracks in three trees: the live library moves on after the 01:30 backup (Plex sync
at 02:00 and on the watcher, the 06:00 daily mix), so the restored P5 only matches in a run between 01:30 and 02:00.
Ryan decided to accept it, so a live gate can now be accepted by hand too: `traqfreq-cutover gate-record c7 --reason
… --accept` (no answer file needed). It counts for P8's gate while the gate doesn't pass by itself, and shows as
accepted with the reason; a live gate is never recorded as passed by hand. The same run fixed the compare leaving out
P3's snapshot ages (`age_s`), which move with the clock (PR #88).

**P5 and the week:** p5 needs jimbo-dj up at :4490, and starting jimbo-dj restarts the week (check 2). So p5 is run
**before** jimbo-dj is stopped, and its answer recorded then. If it doesn't pass because traqfreq's data has moved on
since jimbo-dj stopped syncing (tracks synced since 2026-12-15), that's for Ryan: start jimbo-dj for one p5 run on 23 Dec
and let P8's week start again from there.

## The retirement

`traqfreq-cutover retire --reason …` (on the mini, in traqfreq's container, with `TRAQFREQ_LEGACY_DB` still set and the
mount still there). In order:

1. **Refused** (logged in `cutover_log` as `jimbodj` `refused`) when already retired, when jimbo-dj's file isn't there, or
   when the P8 gate doesn't pass now. The gate is asked in the same process (a copy of the app without the scheduler or
   the watcher), so c1 asks Plex and c2 ListenBrainz as their endpoints do.
2. **jimbo-dj's numbers before:** `legacy.MEASURES` on the reading connection as it is.
3. **The final switch-off checks**, every owned cut-over's, for the record.
4. **The archive:** SQLite's online backup of jimbo-dj's file, opened read-only, inside one read transaction whose row
   counts are the check, into `backups/.partial-jimbodj-final-<day>/jimbodj.sqlite`; `PRAGMA integrity_check` "ok" and
   every table's rows equal, or it's kept aside as `.failed-…` and the retirement refused. Then `manifest.json` (sha256,
   tables, rows, the source's last change) and the folder renamed to `backups/jimbodj-final-<day>/`. The nightly
   backups' pruning only touches day folders, so it's **kept forever**, and jimbo-backup's two jobs copy the backups
   folder to the internal and external drives with it.
5. **The leftovers** (`mb_related`) copied into `library.sqlite` and checked, in one transaction with the `retirement` row
   (its record: the P8 gate, every gate's answer, the switch-off checks, the archive, the leftovers, the measures) and
   the `retired` log entry.
6. **Checked after:** the reading connection, now `library.sqlite` alone, must count the same measures as in step 2;
   if not, the retirement undoes itself and says why.
7. Logged as a `retire` run with its undo.

**Undo:** `traqfreq-cutover unretire --reason …`: the leftovers put aside (`…__rolled_back_<time>`), the row marked
undone, reads back to jimbo-dj's file (so `TRAQFREQ_LEGACY_DB` and the mount must be back first). The archive is kept.
A later `retire` makes a second archive folder.

## What stays on the mini

- **The native analyzer agent** (`jimbodj-analyzer-agent`, launchd `com.ryanjpeterson.jimbo-dj.analyzer`, from
  jimbo-dj's `scripts/install-schedule.sh`) and **jimbodj-text** (`:4491`, launchd `com.ryanjpeterson.jimbo-dj.text`, `scripts/install-text-server.sh`).
  Both run from the venv `JIMBODJ_VENV` (`~/.venvs/jimbo-dj`) that jimbo-dj's `scripts/install-analyzer.sh` builds, not
  from jimbo-dj's container, and neither opens jimbo-dj's database: the agent asks `JIMBODJ_API` (in jimbo-dj's `.env`,
  `http://localhost:4492` since cut-over 3) and its working directory is jimbo-dj's checkout; the text server loads CLAP
  and answers `/embed`. **Decided: they stay as they are**, so **jimbo-dj's checkout, its `.env` and the venv stay** on
  the mini. Only the container stops. Moving them out of jimbo-dj (their own repo, or vendored into traqfreq) is a
  later choice, not P8's: it would change jimbo-dj's code, which this project never does.
- **jimbo-dj's data folder** stays until the archive is on both backup drives and a week has gone by with traqfreq
  running without it. Then it's moved aside (renamed), the agent and text server checked to still answer, and only then
  deleted. That's P8's last step, Ryan's, after T77.

## The gate and P8's end

P8 is done when: the P8 gate passed, `retire` ran, traqfreq has run a week with `TRAQFREQ_LEGACY_DB` unset and no
`/legacy` mount with every page working (the PX crawl live, `scripts/px_gate.py`), and the archive is on both backup
drives.

## Sessions

- **T75** (this session, built): this spec; `retire.py` (the P8 gate, records by hand, the archive, the leftovers, the
  retirement and its undo, the state); `own.reader` reading `library.sqlite` alone once retired; copy and rollback
  refused; the gates and switch-off checks frozen; `can_read` in every guard; the jobs' connections without `jd`;
  `GET /api/retire`, `GET /api/retire/gate`; `traqfreq-cutover retire-gate | retire | unretire | gate-record`;
  `scripts/p8_gate.py`; SETUP's "Retiring jimbo-dj" card. Tests: the retirement on the fixture, every GET endpoint
  without a path answering with `TRAQFREQ_LEGACY_DB` unset.
- **T76** *(built 2026-12-16)* Running without jimbo-dj, end to end: the PX crawl's every route and number page (with their params) on a
  retired fixture with `TRAQFREQ_LEGACY_DB` unset (Python side, like `tests/test_numbers.py`); SETUP's "Legacy database"
  and "Last scan" worded for after (traqfreq's file, its own last sync from `runs`); the `/legacy` mount made optional in
  `docker-compose.yml` (a `JIMBODJ_DATA_DIR` that's empty mounts nothing) and README; `scripts/dev.py` able to make a
  retired dev copy.
  *As built:* `tests/test_retire_crawl.py` asks every URL in `numbers.answers.json` (every route of `px-routes.json`,
  every number page and the links one step down: 429) of the same fixture before and after a retirement; each answers
  the same apart from the cache times and the answers about jimbo-dj itself (`/api/cutovers`, `/api/jobs`, the log).
  It found one bug: saved playlists after the retirement fell back to jimbo-dj's `in_plex` rule (they looked for
  `playlist_servers` only as a temp view); fixed. SETUP's database, last scan and jobs cards and SERVERS' Plex take a
  `retired` flag from their answers and use `*.retired` copy. Compose: `JIMBODJ_DATA_DIR=` and `TRAQFREQ_LEGACY_DB=`
  set empty mount an empty `./data/no-legacy` and read nothing of jimbo-dj's (unset: as before). `scripts/dev.py
  retired` makes `data/dev/retired/` from the seed (aged a week, the gates' answers marked "not checked"), and
  `run --retired` serves it without jimbo-dj's file.
- **T77** After the live retirement: P8's gate record in HANDOFF, `docs/explain` and the deck; anything T76's crawl
  found; the data folder's last step written out for Ryan. If nothing is left, T77 is folded into T76.

The other nine directions as skins: a later phase, planned when Ryan asks.
