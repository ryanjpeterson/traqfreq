"""FastAPI app factory."""

from __future__ import annotations

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

import time
from datetime import date, datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from . import __version__, analysis, ask, backups, brand, c1_gate, c2_gate, c3_gate, c4_gate, c5_gate, c6_gate, c7_gate, counted, d_gate, discover_page, entities, file_tags, gatecache, history, identity, imports, junction, legacy, library, library_gate, matching, neighbours, nightly, numbers, own, periods, playlog, plexsync, playlist_jobs, playlist_push, playlist_writes, playlists, playlists_compare, proposals, reach, reading, recap, release_tracks, retire, scheduler, servers, servers_gate, store, tagfix, tagpages, tags, tags_gate, wishlist
from .settings import Settings
from . import modules as modules_mod


def create_app(settings: Settings | None = None, server_transport=None, ask_transport=None) -> FastAPI:
    """``server_transport``: an ``httpx`` transport for the server readers (tests: ``httpx.MockTransport``)."""
    settings = settings or Settings.from_env()
    app = FastAPI(title="traqfreq", version=__version__)
    app.state.settings = settings
    app.state.server_transport = server_transport
    app.state.ask_transport = ask_transport  # T28: jimbodj-text and Ollama (tests: httpx.MockTransport)
    app.state.readers = None  # None = reading.READERS; tests put their own here

    @app.get("/api/health")
    def health() -> dict:
        db = settings.legacy_db
        return {
            "status": "ok",
            "version": __version__,
            "legacy_db_configured": db is not None,
            "legacy_db_present": bool(db and db.is_file()),
            "jimbodj_retired": own.retired(settings.data_dir) is not None,  # T75: reads traqfreq's file alone
        }

    def read_legacy(fn):
        """The reading connection (own.reader): jimbo-dj's file with traqfreq's copies in front, or traqfreq's
        library.sqlite alone once jimbo-dj is retired (T75)."""
        try:
            conn = own.reader(settings.legacy_db, settings.data_dir)
        except legacy.LegacyDBMissing as e:
            raise HTTPException(503, "TRAQFREQ_LEGACY_DB is not set" if settings.legacy_db is None
                                else f"legacy DB not found: {e}")
        try:
            return fn(conn)
        finally:
            conn.close()

    @app.get("/api/legacy/summary")
    def legacy_summary() -> dict:
        """SETUP's database card: jimbo-dj's numbers counted its way (T76: after the retirement, traqfreq's copies of
        the same tables, ``retired`` true, so SETUP words it for after)."""
        out = read_legacy(legacy.summary)
        return {**out, "retired": own.retired(settings.data_dir) is not None}

    @app.get("/api/cutovers")
    def cutovers() -> dict:
        """P6: each cut-over's state (not copied, owned, rolled back), its copy check and stamp, and the newest
        cut-over log entries, from traqfreq's library.sqlite. Read-only: copies and rollbacks are run with the
        traqfreq-cutover command at deploy. T30: each owned cut-over's switch-off check (jimbo-dj's side now
        against the copy's stamp, with the rows new on jimbo-dj's side), the newest runs, the watcher's state and
        the Plex settings (never the token). T31: the nightly run, the Last.fm settings (never the key) and
        MusicBrainz (on or off; once owned, what's looked up and what's left). T33: the ListenBrainz settings (never
        the token)."""
        out = own.status(settings.data_dir, legacy_db=settings.legacy_db)
        out["watcher"] = plexsync.watch_state()
        out["plex"] = plexsync.settings_view(settings)
        out["nightly"] = nightly.state(settings)
        out["lastfm"] = {"user": settings.lastfm_user, "key_set": bool(settings.lastfm_api_key),
                         "env": ["TRAQFREQ_LASTFM_USER", "TRAQFREQ_LASTFM_API_KEY"]}
        out["listenbrainz"] = {"user": settings.listenbrainz_user, "token_set": bool(settings.listenbrainz_token),
                               "env": ["TRAQFREQ_LISTENBRAINZ_USER", "TRAQFREQ_LISTENBRAINZ_TOKEN"]}
        out["musicbrainz"] = playlog.mb_status(settings)
        return out

    def kept(gid: str, fresh: bool) -> dict | None:
        """The gate's answer built this hour (traqfreq.gatecache), as it was: its refusal raised again; None to ask it."""
        hit = None if fresh else gatecache.read(settings.data_dir, gid)
        if hit is None:
            return None
        if hit["status"] != 200:
            raise HTTPException(hit["status"], hit["value"].get("detail"))
        return gatecache.served(hit)

    @app.get("/api/cutovers/gate")
    def cutovers_gate(fresh: bool = False) -> dict:
        """T31: the gate of cut-over 1 (c1_gate): switch-off, tracks against Plex, Plex plays, Last.fm's count, the P1
        and P2 numbers moving only by what's new, and a sync and an import every night. Read-only; Plex and Last.fm
        with GET only. 409 before the copy. ``scripts/c1_gate.py --url`` prints it."""
        if (hit := kept("c1", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        try:
            return c1_gate.check(settings, app.state.server_transport)
        except LookupError as e:
            raise HTTPException(409, str(e))

    @app.get("/api/imports/gate")
    def imports_gate(fresh: bool = False) -> dict:
        """T34: the gate of cut-over 2 (c2_gate): a week with nothing new on jimbo-dj's side, each upload against its
        files, ListenBrainz's count against its API, counted once, undo and redo (on the fixture, in CI). Read-only;
        ListenBrainz with GET only. 409 before the copy. ``scripts/c2_gate.py --url`` prints it."""
        if (hit := kept("c2", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        try:
            return c2_gate.check(settings)
        except LookupError as e:
            raise HTTPException(409, str(e))

    # --- T32, cut-over 2: history uploads and undo per import (traqfreq.imports) ---------------------------------
    def _step(fn):
        try:
            return fn()
        except playlog.StepRefused as e:
            raise HTTPException(409, str(e))
        except playlog.StepFailed as e:
            raise HTTPException(422, str(e))

    @app.get("/api/imports")
    def imports_list() -> dict:
        """Every import in library.sqlite, newest first, with its state (done, undone, redone) and whether it can be
        undone; the files waiting in the inbox (names and sizes). Read-only."""
        return imports.listing(settings)

    @app.put("/api/imports/files/{source}/{name}")
    async def imports_file(source: str, name: str, request: Request) -> dict:
        """One export file (raw body) into the inbox, as jimbo-dj's ``PUT /api/history/files``. Nothing is read yet."""
        body = await request.body()
        return _step(lambda: imports.store_file(settings, source, name, body))

    @app.delete("/api/imports/files/{source}")
    def imports_clear(source: str) -> dict:
        return _step(lambda: imports.clear(settings, source))

    def _reason(body: dict | None) -> str:
        return str((body or {}).get("reason") or "")

    @app.put("/api/imports/timezone")
    def imports_timezone(body: dict | None = None) -> dict:
        """T34: the listening time zone (meta ``history_tz`` in library.sqlite, jimbo-dj's ``set_listen_tz``); body
        ``{"timezone": "America/New_York" | "", "reason": …}`` ("" goes back to TZ). 409 when refused (before the copy,
        no reason, an unknown zone, the same zone, an import running). Logged in ``runs`` with how to set it back."""
        return _step(lambda: imports.set_timezone(settings, (body or {}).get("timezone"), _reason(body)))

    @app.post("/api/imports/{source}")
    def imports_run(source: str, body: dict | None = None) -> dict:
        """Import what's waiting in the inbox for ``source`` (spotify, applemusic, lastfm) with jimbo-dj's code, or
        (T34) read ``listenbrainz`` or ``lastfm_api`` from the newest listen on; body ``{"reason": …}``. 409 when
        refused (before the copy, no reason, nothing waiting, not set up, another import running), 422 when it failed."""
        return _step(lambda: imports.run(settings, source, _reason(body)))

    @app.post("/api/imports/{import_id}/undo")
    def imports_undo(import_id: int, body: dict | None = None) -> dict:
        """Take out exactly that import's listens (kept aside), put back what it took out, dedupe and rematch."""
        return _step(lambda: imports.undo(settings, import_id, _reason(body)))

    @app.post("/api/imports/{import_id}/redo")
    def imports_redo(import_id: int, body: dict | None = None) -> dict:
        return _step(lambda: imports.redo(settings, import_id, _reason(body)))

    # --- T35, cut-over 3: the server side of jimbo-dj's analyzer (traqfreq.analysis) ---------------------------------
    # The native agent and analyzer call these as they call jimbo-dj's (same paths, same bodies, same replies). Every
    # write is refused (409) until the analysis cut-over is owned; a bad request is 400, as in jimbo-dj.
    def _analysis(fn):
        try:
            return fn()
        except playlog.StepRefused as e:
            raise HTTPException(409, str(e))
        except analysis.BadRequest as e:
            raise HTTPException(400, str(e))
        except LookupError as e:
            raise HTTPException(503, str(e))

    @app.get("/api/analysis/todo")
    def analysis_todo(version: int, limit: int = 100, order: str = "plays", retry_errors: bool = False) -> dict:
        """The queue: tracks to (re)analyse, jimbo-dj's _NEEDS_WORK against traqfreq's tracks, and how many."""
        return _analysis(lambda: analysis.todo(settings, version, limit, order, retry_errors))

    @app.post("/api/analysis/results")
    def analysis_results(results: list[dict] = Body(...)) -> dict:
        """A batch of results, stored with jimbo-dj's analysis_store.save (all or none) and logged (analysis_log)."""
        return _analysis(lambda: analysis.results(settings, results))

    @app.post("/api/analysis/heartbeat")
    def analysis_heartbeat(data: dict = Body(...)) -> dict:
        """The analyzer's progress; the reply tells it whether to pause or stop, and the workers to use."""
        return _analysis(lambda: analysis.heartbeat(settings, data))

    @app.post("/api/analysis/agent")
    def analysis_agent(body: dict = Body(...)) -> dict:
        """The native agent's poll: whether to start a run (and with what), stop it, or wait."""
        return _analysis(lambda: analysis.agent(settings, body))

    @app.post("/api/analysis/start")
    def analysis_start(body: dict | None = None) -> dict:
        """Start a run now (body ``{"reason": …}``): the agent picks it up within about 20 s. Logged in runs."""
        return _analysis(lambda: analysis.start(settings, _reason(body)))

    @app.post("/api/analysis/stop")
    def analysis_stop(body: dict | None = None) -> dict:
        """Stop the running analyzer (body ``{"reason": …}``): it finishes the tracks it's on, posts them and exits."""
        return _analysis(lambda: analysis.stop(settings, _reason(body)))

    @app.get("/api/analysis/pause")
    def analysis_pause_get() -> dict:
        return _analysis(lambda: analysis.pause_state(settings))

    @app.put("/api/analysis/pause")
    def analysis_pause_put(body: dict | None = None) -> dict:
        """``{"paused": true, "hours": 2, "reason": …}`` (hours optional: without it the pause lasts until resumed)."""
        b = body or {}
        return _analysis(lambda: analysis.set_pause(settings, bool(b.get("paused")), b.get("hours"), _reason(b)))

    @app.get("/api/analysis/control")
    def analysis_control() -> dict:
        """The analyzer's settings, its agent, the nightly window, the pause, whose copy it is and the last heartbeat."""
        return _analysis(lambda: analysis.control_state(settings))

    @app.put("/api/analysis/settings")
    def analysis_settings(body: dict | None = None) -> dict:
        """{workers (null: automatic), priority (normal, low, background), clap, nightly, start, stop ("HH:MM" or ""),
        reason}. Logged in runs with the settings before."""
        return _analysis(lambda: analysis.set_settings(settings, body or {}, _reason(body)))

    @app.get("/api/analysis/status")
    def analysis_status(version: int | None = None) -> dict:
        """jimbo-dj's Analysis numbers (done, errors, versions) and its progress, from the reading connection."""
        return _analysis(lambda: analysis.status(settings, version))

    @app.get("/api/analysis/gate")
    def analysis_gate(fresh: bool = False) -> dict:
        """T35: the gate of cut-over 3 (c3_gate): a week with jimbo-dj's analyzer tables unmoved, a nightly run every
        night, every track new since cut-over 1 analysed, the Analysis numbers explained by the logged results, and
        the P5 trees (scripts/p5_gate.py). Read-only. 409 before the copy. ``scripts/c3_gate.py --url`` prints it."""
        if (hit := kept("c3", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        try:
            return c3_gate.check(settings)
        except LookupError as e:
            raise HTTPException(409, str(e))

    @app.get("/api/analysis/log")
    def analysis_log(limit: int = 20) -> dict:
        """The newest batches of results: each track, its status and what it had before."""
        return {"batches": analysis.log(settings, min(max(limit, 1), 200))}

    @app.get("/api/legacy/activity")
    def legacy_activity() -> dict:
        """Last scan and recent jobs, read from jimbo-dj's DB (read-only). T76: after the retirement, from
        traqfreq's library.sqlite (its own sync's meta.last_sync, the copied imports), ``retired`` true."""
        return {**read_legacy(legacy.activity), "retired": own.retired(settings.data_dir) is not None}

    def read_history(fn):
        def run(conn):
            try:
                return fn(conn)
            except history.NoHistory:
                raise HTTPException(404, "jimbo-dj's database has no listens table")
            except ValueError as e:
                raise HTTPException(400, str(e))
        return read_legacy(run)

    def history_summary(conn) -> tuple[dict, dict]:
        """The built summary, from traqfreq's stats cache (its own database), rebuilt when jimbo-dj's data or
        the time zone changes."""
        return store.cached(settings.data_dir, "history.summary", history.cache_key(conn, settings.tz),
                            lambda: history.summary(conn, settings.tz))

    @app.get("/api/history/overview")
    def history_overview() -> dict:
        """Plays and the listens that aren't plays, by source and year, top artists, counted the way jimbo-dj
        counts them. Read from the stats cache."""
        def run(conn):
            value, info = history_summary(conn)
            return {**value["overview"], "cache": info}
        return read_history(run)

    @app.get("/api/history/heatmap")
    def history_heatmap(year: int | None = None) -> dict:
        """Plays per day for a year of days (the last 53 weeks, or one calendar year), with five levels."""
        def run(conn):
            value, info = history_summary(conn)
            tz = history.listen_tz(conn, settings.tz)
            return {**history.heatmap(value["days"], tz, year, datetime.now(tz).date()), "cache": info}
        return read_history(run)

    @app.get("/api/history/counted")
    def history_counted() -> dict:
        """Counted once: how far each repeat and duplicate was from the listen it repeats or duplicates, and the
        read-only checks (bursts, loops, steady rhythms). Read from the stats cache, same key as the summary."""
        def run(conn):
            tz = history.listen_tz(conn, settings.tz)
            value, info = store.cached(settings.data_dir, "history.counted", history.cache_key(conn, settings.tz),
                                       lambda: counted.counted(conn, tz))
            return {**value, "cache": info}
        return read_history(run)

    @app.get("/api/history/listens")
    def history_listens(status: str = "play", source: str | None = None, year: int | None = None,
                        period: str | None = None, artist: str | None = None, matched: bool | None = None,
                        of: str | None = None, gap: str | None = None, start: int | None = None,
                        end: int | None = None, song: str | None = None, album: str | None = None,
                        hour: int | None = None, weekday: int | None = None, artist_tag: str | None = None,
                        import_id: int | None = Query(None, alias="import"), tag: str | None = None,
                        limit: int = 50, offset: int = 0) -> dict:
        """The rows behind each HISTORY number (status play, too_short, repeat or duplicate; optional source,
        year, period YYYY / YYYY-MM / YYYY-MM-DD, artist key, matched, of = dup_of, gap a-b / none, start and
        end in UTC epoch seconds; T8: song = match_key, album = Top's album key, hour 0-23, weekday 0-6; PX: status any,
        import = one import's listens; TX4: tag = the listens of the tracks carrying a tag)."""
        return read_history(lambda c: history.listens(c, status, source or None, year, limit, offset, settings.tz,
                                                      period or None, artist or None, matched, of or None,
                                                      gap or None, start, end, song or None, album or None,
                                                      hour, weekday, artist_tag or None, import_id, tag or None))

    # --- T8: Years, On this day, Wrapped, Top, and the P1 gate ---------------------------------------------

    def period_ctx(conn):
        """(time zone, cache key, Names) for jimbo-dj's data as it is now."""
        tz = history.listen_tz(conn, settings.tz)
        key = f"{history.cache_key(conn, settings.tz)}|p{periods.PERIOD_VERSION}"
        return tz, key, periods.names(conn, key)

    def jd_today() -> str:
        """Today in jimbo-dj's TZ (schedule.tz: TZ, else America/Denver): its daily rows' stamps end with it."""
        try:
            zone = ZoneInfo(settings.tz or history.DEFAULT_TZ)
        except Exception:  # noqa: BLE001
            zone = ZoneInfo("UTC")
        return datetime.now(zone).date().isoformat()

    def daily_build(conn):
        tz, key, nm = period_ctx(conn)
        today = datetime.now(tz).date()
        return store.cached(settings.data_dir, "history.daily", f"{key}|{today.isoformat()}",
                            lambda: periods.daily(conn, tz, nm, today))

    def wrapped_build(conn, period: str):
        y, m, d = periods.parse_wrapped(period)
        p = periods.wrapped_key(y, m, d)
        tz, key, nm = period_ctx(conn)
        return store.cached(settings.data_dir, f"history.wrapped:{p}", key, lambda: periods.wrapped(conn, tz, nm, y, m, d))

    @app.get("/api/history/years")
    def history_years() -> dict:
        """Every year's plays and hours, on this day in earlier years, and jimbo-dj's overview highlights,
        worked out the way jimbo-dj's overview works them out. Rebuilt daily and when the data changes."""
        def run(conn):
            value, info = daily_build(conn)
            return {**value, "cache": info}
        return read_history(run)

    @app.get("/api/history/period")
    def history_period(kind: str = "year", at: str | None = None) -> dict:
        """The Years page's recap: a year, month, week (Monday to Sunday) or day of plays against the period before
        (cut at the same point while it runs): plays, hours, artists, songs, albums, new artists, the top artists,
        albums and songs with their plays then and now, and the period by month, day or hour. ``at`` is any day in
        it (YYYY-MM-DD, default today). traqfreq's own view, beside jimbo-dj's Wrapped (which the P1 gate checks)."""
        def run(conn):
            if kind not in recap.KINDS:
                raise ValueError(f"kind is one of {', '.join(recap.KINDS)}")
            tz, key, nm = period_ctx(conn)
            today = datetime.now(tz).date()
            try:
                day = date.fromisoformat(at) if at else today
            except ValueError:
                raise ValueError("at is a day, YYYY-MM-DD")
            first = recap.bounds(kind, day)[0]
            value, info = store.cached(
                settings.data_dir, f"history.recap:{kind}:{first.isoformat()}",
                f"{key}|r{recap.RECAP_VERSION}|{today.isoformat()}|{datetime.now(tz).hour}",
                lambda: recap.summary(conn, tz, nm, kind, day, today))
            return {**value, "cache": info}
        return read_history(run)

    def plex_thumb(key: int):
        """The kept copy of a Plex item's picture (an album's cover, an artist's photo), fetched once with a GET; None
        when Plex has none (remembered for a day, so a card without one doesn't ask Plex on every look)."""
        folder = settings.data_dir / "art"
        f, none = folder / f"{key}.jpg", folder / f"{key}.none"
        if f.is_file():
            return f
        if none.is_file() and time.time() - none.stat().st_mtime < 86400:
            return None
        import httpx

        try:
            with httpx.Client(transport=app.state.server_transport, timeout=20, follow_redirects=True) as c:
                r = c.get(f"{settings.plex_url.rstrip('/')}/photo/:/transcode",
                          params={"width": 480, "height": 480, "minSize": 1, "url": f"/library/metadata/{key}/thumb"},
                          headers={"X-Plex-Token": settings.plex_token, "Accept": "image/jpeg"})
        except httpx.HTTPError:
            return None  # Plex away: not remembered, asked again next time
        folder.mkdir(parents=True, exist_ok=True)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
            none.touch()
            return None
        f.write_bytes(r.content)
        return f

    @app.get("/api/history/art/{key}")
    def history_art(key: int, or_: int | None = Query(None, alias="or")):
        """A Plex item's picture for the Years cards: an album's cover, an artist's photo (``or``: the album to show
        when the artist has none). GET only, the token stays here, kept in the data folder. 404 when Plex isn't set up
        or has no picture: the card then shows initials."""
        if not (settings.plex_url and settings.plex_token):
            raise HTTPException(404, "Plex isn't set up")
        f = plex_thumb(key) or (plex_thumb(or_) if or_ else None)
        if f is None:
            raise HTTPException(404, "no picture")
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=604800"})

    @app.get("/api/history/on-this-day")
    def history_on_this_day() -> dict:
        """Today's date in earlier years: plays and the top three songs of each year."""
        def run(conn):
            value, info = daily_build(conn)
            return {"today": value.get("today"), "on_this_day": value.get("on_this_day", []),
                    "timezone": value.get("timezone"), "cache": info}
        return read_history(run)

    @app.get("/api/history/wrapped")
    def history_wrapped(period: str) -> dict:
        """Wrapped for a year (YYYY), a month (YYYY-MM) or a day (YYYY-MM-DD), number for number as jimbo-dj's."""
        def run(conn):
            value, info = wrapped_build(conn, period)
            return {**value, "cache": info}
        return read_history(run)

    @app.get("/api/history/top")
    def history_top(period: str = "all", kind: str = "artists", sort: str = "plays", source: str | None = None,
                    page: int = 1, per: int = 48) -> dict:
        """Top artists, songs or albums for a period (all, 30d, 12m, YYYY, YYYY-MM) by plays or minutes."""
        def run(conn):
            if kind not in periods.TOP_KINDS:
                raise ValueError(f"kind is one of {', '.join(periods.TOP_KINDS)}")
            if sort not in periods.TOP_SORTS:
                raise ValueError("sort is plays or minutes")
            tz, key, nm = period_ctx(conn)
            if period in ("30d", "12m"):
                key = f"{key}|{datetime.now(tz).date().isoformat()}"
            periods.top_range(conn, tz, period)  # a bad period is a 400 before anything is built
            value, info = store.cached(settings.data_dir, f"history.top:{period}:{source or ''}", key,
                                       lambda: periods.top(conn, tz, nm, period, source or None))
            return {**periods.top_page(value, kind, sort, page, per), "cache": info}
        return read_history(run)

    @app.get("/api/history/compare")
    def history_compare() -> dict:
        """The P1 gate: every HISTORY number jimbo-dj stored (stats history.overview and every history.wrapped)
        next to traqfreq's for the same period, with matches; a stale stored row is said to be stale."""
        def run(conn):
            value, info = history_compare_value(conn)
            return {**value, "cache": info}
        return read_history(run)

    def history_compare_value(conn) -> tuple[dict, dict]:
        tz, key, nm = period_ctx(conn)
        today = jd_today()
        return store.cached(
            settings.data_dir, "history.compare", f"{key}|{today}|{datetime.now(tz).date()}|{periods.gate_key(conn)}",
            lambda: periods.compare(conn, tz, nm, today, overview_of=lambda: daily_build(conn)[0],
                                    wrapped_of=lambda p: wrapped_build(conn, p)[0]))

    # --- PX (TX1): every number opens its own page --------------------------------------------------------

    @app.get("/api/numbers")
    def numbers_list() -> dict:
        """Every metric in the registry: its id, module, label key, row kind, params, rule's source and the pages
        that show it."""
        return numbers.listing()

    @app.get("/api/numbers/{metric_id}")
    def number_page(metric_id: str, request: Request) -> dict:
        """A number's page: its value (as the page shows it), its rule and query, the first rows and their total,
        the rows over time and what's in them, each opening the same number narrowed. Params are the filters of its
        rows, by the rows endpoint's names. 404: no such number; 400: a param it doesn't take or a bad value."""
        try:
            numbers.metric(metric_id)
        except numbers.UnknownNumber as e:
            raise HTTPException(404, str(e))
        raw = dict(request.query_params)
        stats_of = lambda c: lambda: store.cached(settings.data_dir, "library.stats", library.cache_key(c),  # noqa: E731
                                                  lambda: library.stats(c, settings.tz))[0]
        answer = lambda c: numbers.answer(c, metric_id, raw, settings.tz,  # noqa: E731
                                          lambda: history_summary(c)[0], stats_of(c), settings.data_dir,
                                          settings.plex_roots, settings, lambda name: cached_answer(c, name))
        module = numbers.metric(metric_id).module
        if metric_id.startswith("library.playlist_"):
            return read_playlists(answer)
        if module == "L":
            return read_entity(answer)
        if module == "T":
            return read_tags(answer)
        if module == "S":
            return read_setup(answer)
        if module == "D":
            return read_discover(answer)
        return read_history(answer)

    # --- T46: DISCOVER (read-only; shown only while the DISCOVER switch is on) ------------------------------------

    def read_discover(fn):
        """DISCOVER's answers: 404 for no such artist, album, song or style (or a cache not made yet), 400 for bad
        params."""
        def run(conn):
            try:
                return fn(conn)
            except (discover_page.NotFound, discover_page.NotReady, library.NoLibrary, tags.NotFound,
                    numbers.UnknownNumber, LookupError) as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
        return read_legacy(run)

    def discover_on() -> None:
        if "D" not in modules_mod.on(settings):
            raise HTTPException(404, "DISCOVER is switched off (SETUP → Modules)")

    @app.get("/api/discover")
    def discover_home() -> dict:
        """T46: the DISCOVER page: new releases (jimbo-dj's GET /api/releases: out now, coming soon, owned, and the
        followed artists' status) and the journey (its GET /api/journey: phases, eras and firsts), each part null with
        the reason while its cache isn't there."""
        discover_on()

        def run(conn):
            have = discover_page.ready(conn)
            out: dict = {"ready": have, "releases": None, "journey": None}
            if have["releases"]:
                out["releases"] = discover_page.releases_page(conn, settings.tz)
            if have["journey"]:
                out["journey"] = discover_page.journey_page(conn)
            # T47: played not owned, missing tracks and the wishlist, each counted (their own pages list them)
            un = discover_page.unowned_page(conn, 0)["totals"] if discover_page._unowned_ready(conn) else None
            out["parts"] = {"unowned": un, "albums": release_tracks.summary(release_tracks.albums(conn, settings.data_dir)),
                            "wishlist": len(wishlist.items(settings.data_dir))}
            out["wished"] = wishlist.listed_keys(settings.data_dir)
            # T48: the album of the day and the dig, and the neighbours of the artist played most lately
            out["day"] = neighbours.day_page(conn, settings.tz)
            seed = neighbours.home_seed(conn)
            out["neighbours"] = neighbours.neighbours_page(conn, {"artist_key": seed}, settings.tz) if seed else None
            return out
        return read_discover(run)

    # --- T47: played not owned, missing tracks, the wishlist ------------------------------------------------------

    @app.get("/api/discover/unowned")
    def discover_unowned() -> dict:
        """T47: what you've played that isn't in the library (jimbo-dj's GET /api/history/missing, pages.missing
        vendored): the most played 100 artists, albums and songs, each with its plays' params and wishlist key."""
        discover_on()
        return read_discover(lambda c: {**discover_page.unowned_page(c), "wished": wishlist.listed_keys(settings.data_dir)})

    @app.get("/api/discover/tracks")
    def discover_tracks() -> dict:
        """T47: missing tracks: every album with a live track against its MusicBrainz release's track list
        (mb_release_tracks, the release_tracks job), each saying its state (an album with no match says so)."""
        discover_on()

        def run(conn):
            rows = release_tracks.albums(conn, settings.data_dir)
            return {"albums": rows, "counts": release_tracks.summary(rows),
                    "rules": {k: v.format(interval=release_tracks.musicbrainz.INTERVAL, days=release_tracks.REFRESH_DAYS)
                              for k, v in release_tracks.RULES.items()},
                    "job": scheduler.job_state(settings, "release_tracks"),
                    "musicbrainz": release_tracks.musicbrainz.enabled(),
                    "wished": wishlist.listed_keys(settings.data_dir)}
        return read_discover(run)

    @app.get("/api/discover/wishlist")
    def discover_wishlist() -> dict:
        """T47: the wishlist (traqfreq's table): what's on it, by kind and where it came from, and its newest changes,
        each with its reason and undo."""
        discover_on()
        return wishlist.page(settings.data_dir)

    def _wish(fn):
        discover_on()
        try:
            return fn()
        except wishlist.BadRequest as e:
            raise HTTPException(400, str(e))
        except playlog.StepRefused as e:
            raise HTTPException(409, str(e))

    @app.post("/api/discover/wishlist")
    def discover_wish_add(body: dict | None = None) -> dict:
        """T47: add an artist, album or track: ``{kind, artist, title?, album?, mbid?, origin, reason}`` (origin:
        unowned, gaps or releases). Logged (wishlist_log and runs) with its reason and undo; 409 when it's on already
        or there's no reason, 400 for a bad item."""
        b = body or {}
        return _wish(lambda: wishlist.add(settings, b, _reason(b)))

    @app.post("/api/discover/wishlist/remove")
    def discover_wish_remove(body: dict | None = None) -> dict:
        """T47: take an item off: ``{key, reason}``. Logged with its undo; 409 when it isn't on it."""
        b = body or {}
        return _wish(lambda: wishlist.remove(settings, str(b.get("key") or ""), _reason(b)))

    @app.post("/api/discover/wishlist/undo/{change_id}")
    def discover_wish_undo(change_id: int, body: dict | None = None) -> dict:
        """T47: undo one change (``{reason}``): the item goes back as it was before it. 409 when already undone or
        changed since; 400 for no such change."""
        return _wish(lambda: wishlist.undo(settings, change_id, _reason(body)))

    @app.get("/api/discover/story")
    def discover_story(request: Request) -> dict:
        """T46: the story of one artist (artist_key, or artist: a normalised name only in the history), album
        (album_key), song (track: every copy) or style: its dated moments, each with its plays, and its phases."""
        discover_on()
        raw = dict(request.query_params)
        params = {k: raw[k] for k in discover_page.SUBJECTS if raw.get(k)}
        for k in ("artist_key", "album_key", "track"):
            if k in params:
                try:
                    params[k] = int(params[k])
                except ValueError:
                    raise HTTPException(400, f"{k} is a whole number")
        return read_discover(lambda c: discover_page.story_page(c, params, settings.tz))

    @app.get("/api/discover/rows/{name}")
    def discover_rows(name: str, request: Request, offset: int = 0, limit: int = 100) -> dict:
        """T46: every row a DISCOVER number counts (its "All N rows" page), paged."""
        discover_on()
        raw = {k: v for k, v in request.query_params.items() if k not in ("offset", "limit")}
        return read_discover(lambda c: numbers.discover_rows(c, f"discover.{name}", raw, settings.tz, offset, limit,
                                                             settings.data_dir))

    # --- T48: neighbours, the album of the day and the dig, DISCOVER's gate ---------------------------------------

    @app.get("/api/discover/neighbours")
    def discover_neighbours(artist_key: int | None = None, style: str | None = None) -> dict:
        """T48: the neighbours of a library artist (artist_key) or an analyzer style: by sound (jimbo-dj's Radio,
        similar.more_like over the vectors index) and, for an artist, by MusicBrainz relations where cached; each with
        why it's there."""
        discover_on()
        params = {k: v for k, v in (("artist_key", artist_key), ("style", style)) if v not in (None, "")}
        return read_discover(lambda c: neighbours.neighbours_page(c, params, settings.tz))

    @app.get("/api/discover/day")
    def discover_day() -> dict:
        """T48: jimbo-dj's GET /api/discover (Home's discovery): the album of the day and the newest library dig."""
        discover_on()
        return read_discover(lambda c: neighbours.day_page(c, settings.tz))

    @app.get("/api/discover/gate")
    def discover_gate(fresh: bool = False) -> dict:
        """T48: DISCOVER's gate (d_gate): the same as jimbo-dj on the copy day, a week of jobs, every number and
        wishlist change accounted for. Read-only; answers whatever the switch (SETUP shows it). ``scripts/d_gate.py
        --url`` prints it."""
        if (hit := kept("d", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        return d_gate.check(settings)

    def cached_answer(conn, name: str) -> dict:
        """PX (TX3): a TAGS or SETUP page's own answer, from the cache its endpoint uses (the value as it shows it)."""
        if name == "tags.ladder":
            return ladder_value(conn)
        if name == "tags.proposals":
            return proposals_value(conn)
        if name == "servers.identity":
            return store.cached(settings.data_dir, "servers.identity", identity.cache_key(conn, settings.plex_roots),
                                lambda: identity.summary(conn, settings.plex_roots))[0]
        if name == "servers.matches":
            return matching.report(conn, settings.data_dir, settings.plex_roots)
        if name == "runs":
            return scheduler.runs_log(settings, limit=1)
        if name == "legacy.summary":
            return legacy.summary(conn)
        if name == "history.compare":
            return history_compare_value(conn)[0]
        if name == "library.compare":
            return library_compare_value(conn)[0]
        raise LookupError(f"no cached answer {name!r}")

    def read_setup(fn):
        """SETUP's numbers (TX3): SERVERS' identity and matches, the log, jimbo-dj's tables and the gates."""
        def run(conn):
            try:
                return fn(conn)
            except (identity.NoLibrary, library.NoLibrary, history.NoHistory, LookupError) as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
        return read_legacy(run)

    # --- T9: LIBRARY numbers and their rows -------------------------------------------------------------

    def read_library(fn):
        def run(conn):
            try:
                return fn(conn)
            except library.NoLibrary:
                raise HTTPException(404, "jimbo-dj's database has no tracks table")
            except ValueError as e:
                raise HTTPException(400, str(e))
        return read_legacy(run)

    @app.get("/api/library/stats")
    def library_stats() -> dict:
        """jimbo-dj's library numbers (its library.stats, counted its way), each with its rule and the query for
        its rows; folders as jimbo-dj stored them. Read from the stats cache (key: last sync, history version,
        analyzer version and results)."""
        def run(conn):
            value, info = store.cached(settings.data_dir, "library.stats", library.cache_key(conn),
                                       lambda: library.stats(conn, settings.tz))
            return {**value, "cache": info}
        return read_library(run)

    @app.get("/api/library/tracks")
    def library_tracks(codec: str | None = None, container: str | None = None, bitrate: str | None = None,
                       played: bool | None = None, rated: bool | None = None, sonic: bool | None = None,
                       analysis: str | None = None, mapped: bool | None = None, multi_part: bool | None = None,
                       removed: bool = False, artist_key: int | None = None, album_key: int | None = None,
                       sort: str = "artist", limit: int = 50, offset: int = 0, facet: str | None = None,
                       value: str | None = None, heard: bool | None = None, source: str | None = None,
                       track: int | None = None, decade: int | None = None, artist: int | None = None) -> dict:
        """The rows behind each LIBRARY number: live tracks (or removed ones) by codec, container, bitrate
        bucket, played, rated, Plex sonic analysis, jimbo-dj's analyzer (ok, error, older, none), mapped,
        multi-part, artist or album, or (T12) one bar of jimbo-dj's Library charts (facet and value, e.g.
        facet=format&value=FLAC); each with its plays (jimbo-dj's plays_of). PX (TX2): one copy (track), its
        album's decade (decade=1990), an artist page's tracks (artist: its albums and its songs on others')."""
        return read_library(lambda c: library.tracks(
            c, codec, container, bitrate or None, played, rated, sonic, analysis or None, mapped, multi_part,
            removed, artist_key, album_key, sort, limit, offset, settings.tz, facet or None,
            value if facet else None, heard, source or None, track, decade, artist))

    @app.get("/api/library/compare")
    def library_compare() -> dict:
        """The P2 gate: every LIBRARY number jimbo-dj stored (stats library.stats and library.charts) next to
        traqfreq's, with matches and whether the stored row is fresh. Folders, genres and styles aren't
        compared (shown as stored). Read from the stats cache."""
        def run(conn):
            value, info = library_compare_value(conn)
            return {**value, "cache": info}
        return read_library(run)

    def library_compare_value(conn) -> tuple[dict, dict]:
        tz = library_gate.zone(conn, settings.tz)
        stats_of = lambda: store.cached(settings.data_dir, "library.stats", library.cache_key(conn),  # noqa: E731
                                        lambda: library.stats(conn))[0]
        return store.cached(settings.data_dir, "library.compare", library_gate.cache_key(conn, tz),
                            lambda: library_gate.compare(conn, tz, stats_of=stats_of))

    # --- T11: albums, artists, a track ---------------------------------------------------------------------

    def read_entity(fn):
        def run(conn):
            try:
                return fn(conn)
            except entities.NotFound as e:
                raise HTTPException(404, str(e))
        return read_library(run)

    @app.get("/api/library/albums")
    def library_albums(sort: str = "plays", limit: int = 50, offset: int = 0, artist_key: int | None = None,
                       decade: int | None = None) -> dict:
        """jimbo-dj's Library → Albums: every live album with its tracks, plays (SUM of plays_of), newest added
        and year; sort plays, added (jimbo-dj's), name or year. PX (TX2): of one artist_key, of one decade."""
        return read_entity(lambda c: entities.entity_list(c, "albums", sort, limit, offset, settings.tz,
                                                          artist_key, decade))

    @app.get("/api/library/artists")
    def library_artists(sort: str = "plays", limit: int = 50, offset: int = 0) -> dict:
        """jimbo-dj's Library → Artists, the same way."""
        return read_entity(lambda c: entities.entity_list(c, "artists", sort, limit, offset, settings.tz))

    @app.get("/api/library/album/{key}")
    def library_album(key: int) -> dict:
        """An album: its tracks in disc and track order with plays and other copies, and their listens."""
        return read_entity(lambda c: {**entities.album(c, key, settings.tz),
                                       "tags": tagpages.entity_tags(c, "album", key)})  # TX4

    @app.get("/api/library/artist/{key}")
    def library_artist(key: int) -> dict:
        """An artist: its albums, top songs, plays and listens."""
        return read_entity(lambda c: {**entities.artist(c, key, settings.tz),
                                       "tags": tagpages.entity_tags(c, "artist", key)})  # TX4

    @app.get("/api/library/track/{key}")
    def library_track(key: int) -> dict:
        """A track: file facts, jimbo-dj's analysis, plays (plays_of), listens by source, and its song's copies."""
        return read_entity(lambda c: {**entities.track(c, key, settings.tz),
                                       "tags": tagpages.entity_tags(c, "track", key)})  # TX4

    @app.get("/api/library/plays")
    def library_plays(track: int | None = None, album: int | None = None, artist: int | None = None,
                      song: bool = False, source: str | None = None, limit: int = 50, offset: int = 0,
                      year: int | None = None) -> dict:
        """The counted listens behind an album's, artist's or track's history numbers, newest first; PX (TX2):
        of one year, in the listening time zone."""
        return read_entity(lambda c: entities.plays(c, track, album, artist, song, source or None, limit, offset,
                                                    settings.tz, year))

    # --- T13: SERVERS, track identity (the Plex side) ------------------------------------------------------

    @app.get("/api/servers")
    def servers_status() -> dict:
        """Plex (through jimbo-dj's database), Jellyfin and Navidrome: set up or not, with which settings
        (secrets only as set or not set). traqfreq never writes to any server."""
        conn = None
        if own.can_read(settings.legacy_db, settings.data_dir):
            try:
                conn = own.reader(settings.legacy_db, settings.data_dir)
            except legacy.LegacyDBMissing:
                conn = None
        try:
            out = servers.status(conn, settings)
        finally:
            if conn is not None:
                conn.close()
        for s in out["servers"]:
            if s["server"] in reading.READERS:
                s["refresh"] = reading.state(settings, s["server"], limit=1)
        return out

    def read_identity(fn):
        def run(conn):
            try:
                return fn(conn)
            except identity.NoLibrary as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
        return read_legacy(run)

    @app.get("/api/servers/identity")
    def servers_identity() -> dict:
        """Every live Plex copy's identity: file key, song, match key; Plex's music folders and where they come
        from; each count with its rule and its rows. Read from the stats cache (servers.identity)."""
        def run(conn):
            value, info = store.cached(settings.data_dir, "servers.identity",
                                       identity.cache_key(conn, settings.plex_roots),
                                       lambda: identity.summary(conn, settings.plex_roots))
            return {**value, "cache": info}
        return read_identity(run)

    @app.get("/api/servers/copies")
    def servers_copies(issue: str | None = None, song: str | None = None, file: str | None = None,
                       has_file: bool | None = None, versions: bool | None = None, rating_key: int | None = None,
                       sort: str = "file", limit: int = 50, offset: int = 0) -> dict:
        """The copies behind each identity count: by issue, song key, file key, with or without a file key,
        songs with more than one copy, or one rating key."""
        return read_identity(lambda c: identity.copies(c, settings.plex_roots, issue or None, song or None,
                                                       file or None, has_file, versions, rating_key, sort,
                                                       limit, offset))

    # --- T14: SERVERS, matching on snapshots -----------------------------------------------------------

    @app.get("/api/servers/matches")
    def servers_matches(server: str | None = None, tier: str | None = None, reason: str | None = None,
                        rating_key: int | None = None, side: str | None = None, limit: int = 50,
                        offset: int = 0) -> dict:
        """Every Plex copy matched to the Jellyfin and Navidrome items in their stored snapshots (file, then
        MusicBrainz IDs, then tags; one to one), and Jellyfin to Navidrome; every unmatched copy and item with
        its reason. Each count with its rule and its rows: ``server`` (jellyfin, navidrome,
        jellyfin-navidrome), ``tier`` or ``reason``; PX (TX3): ``side`` (both: matched; left or right: unmatched on
        that side); ``rating_key`` = one Plex copy's rows (the track page's
        "On servers", T15). Nothing is sent to any server."""
        return read_identity(lambda c: matching.report(c, settings.data_dir, settings.plex_roots, server or None,
                                                       tier or None, reason or None, limit, offset, rating_key,
                                                       side or None))

    # --- T19: the P3 gate --------------------------------------------------------------------------------

    @app.get("/api/servers/compare")
    def servers_compare(seed: int | None = None) -> dict:
        """The P3 gate: (1) one to one per server, (2) every unmatched copy and item has a reason and they add up,
        (3) a spot check of every case plus 20 copies at random (``seed``; default today's date), each asked of
        Jellyfin and Navidrome by ID now (GET only): file and duration within 2 s of Plex's. Not cached: the
        spot check asks the servers each time. Writes nothing anywhere."""
        return read_identity(lambda c: servers_gate.compare(c, settings, seed, app.state.server_transport))

    # --- T16: SERVERS, reading servers (GET only) ---------------------------------------------------------

    def known_server(server: str) -> None:
        if server == "plex":
            raise HTTPException(400, {"error": "plex", "message": "Plex is read through jimbo-dj's database (its last "
                                      "sync), not by traqfreq: there is nothing to refresh here."})
        if server not in reading.READERS:
            raise HTTPException(404, {"error": "unknown", "message": f"No server called {server!r}."})

    @app.post("/api/servers/{server}/refresh")
    def servers_refresh(server: str) -> dict:
        """Read one server whole (GET requests only) and store its snapshot in traqfreq's own database, replacing
        the one before. One refresh at a time per server; each is logged with its counts or its error. Writes
        nothing to the server, to jimbo-dj's database or to any file but traqfreq's database."""
        known_server(server)
        try:
            entry = reading.refresh(server, settings, app.state.server_transport, app.state.readers)
        except reading.NotSetUp as e:
            raise HTTPException(409, {"error": "not_set_up", "message": str(e),
                                      "missing": reading.missing_settings(server, settings)})
        except reading.Busy as e:
            raise HTTPException(409, {"error": "busy", "message": str(e)})
        except reading.ReaderMissing as e:
            raise HTTPException(501, {"error": "no_reader", "message": str(e)})
        except reading.ServerError as e:
            raise HTTPException(502, {"error": "server", "message": e.message, "status": e.status})
        return {"refresh": entry, **reading.state(settings, server)}

    @app.get("/api/servers/{server}/refreshes")
    def servers_refreshes(server: str, limit: int = 10) -> dict:
        """A server's refresh log, newest first: when, done or failed, its counts or the server's message."""
        known_server(server)
        return reading.state(settings, server, limit)

    # --- T20: TAGS, the ladder (read-only) -----------------------------------------------------------------

    def read_tags(fn):
        def run(conn):
            try:
                return fn(conn)
            except tags.NoTags as e:
                raise HTTPException(404, f"jimbo-dj's database has no tag tables ({e})")
            except tags.NotFound as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
        return read_legacy(run)

    @app.get("/api/tags/ladder")
    def tags_ladder() -> dict:
        """Every genre tag in use on its rungs, broad to specific (jimbo-dj's tag rules, vendored), with the
        numbers behind each and the agreement with jimbo-dj's families (run here and as it stored them). Read
        from the stats cache (key: jimbo-dj's tag data stamp)."""
        def run(conn):
            value, info = store.cached(settings.data_dir, "tags.ladder", tags.cache_key(conn),
                                       lambda: tags.overview(conn))
            return {**value, "cache": info}
        return read_tags(run)

    @app.get("/api/tags/albums")
    def tags_albums(tag: str, set: str = "carries", limit: int = 50, offset: int = 0,  # noqa: A002
                    artist_key: int | None = None, decade: int | None = None, also: str | None = None) -> dict:
        """The albums behind a tag's number: carrying it, under it (it or a tag below it), or missing it (a
        broad tag); PX (TX3): one artist's (``artist_key``) or one decade's (the album's year); TX4: those carrying
        a second tag too (``also``)."""
        return read_tags(lambda c: tags.albums(c, tag, set, limit, offset, artist_key, decade, also or None))

    @app.get("/api/tags/artists")
    def tags_artists(tag: str, limit: int = 50, offset: int = 0) -> dict:
        """The artists whose Plex artist genres name a tag."""
        return read_tags(lambda c: tags.artists(c, tag, limit, offset))

    # --- T21: tracks tagged one by one (read-only) ----------------------------------------------------------

    @app.get("/api/tags/album/{key}")
    def tags_album(key: int) -> dict:
        """An album's live tracks with their tags (jimbo-dj's per-track rule), the tracks that differ from the
        album, and the tags its tracks and files carry that speak for it."""
        return read_tags(lambda c: tags.album(c, key))

    @app.get("/api/tags/track/{key}")
    def tags_track(key: int) -> dict:
        """A live track's tags by source (its own and its file's, its album's and artist's Plex genres,
        MusicBrainz votes, the analyzer's styles with their scores), each on its rung of the ladder, and its tags."""
        return read_tags(lambda c: tags.track(c, key))

    @app.get("/api/tags/tracks/check")
    def tags_tracks_check() -> dict:
        """Gate check 2: every live track's tags against jimbo-dj's _genre_tags, and its kept styles against
        genres.Styles.sound_genres (both vendored, run here). Cached (key: the tag and styles data stamps)."""
        def run(conn):
            value, info = store.cached(settings.data_dir, "tags.tracks", tags.track_check_key(conn),
                                       lambda: tags.track_check(conn))
            return {**value, "cache": info}
        return read_tags(run)

    # --- T22: the proposals inbox (shown, never applied) and gate check 3 ------------------------------------

    @app.get("/api/tags/proposals")
    def tags_proposals() -> dict:
        """Every album's proposed change, grouped as jimbo-dj's audit groups them (kinds of issue, fixes,
        suggestions), traqfreq's own ladder proposals and rule questions, Fix in Plex's preview counts, and gate
        check 3 against jimbo-dj's stored library.tags. Nothing is applied: Fix in Plex stays in jimbo-dj until
        P6. Cached (key: jimbo-dj's tag data stamp)."""
        def run(conn):
            value, info = store.cached(settings.data_dir, "tags.proposals", proposals.cache_key(conn),
                                       lambda: proposals.inbox(conn))
            owned = tagfix.is_owned(settings)  # T40: Fix in Plex is traqfreq's once the tags cut-over is owned
            return {**value, "cache": info,
                    "fix_in_plex": {**value["fix_in_plex"], "where": "traqfreq" if owned else "jimbo-dj",
                                    "owned": owned}}
        return read_tags(run)

    @app.get("/api/tags/proposals/albums")
    def tags_proposals_albums(group: str = "all", value: str | None = None, limit: int = 50, offset: int = 0) -> dict:
        """The albums behind one of the inbox's numbers (group all, kind, fix, suggest, ladder or rule), each
        before and after Fix in Plex's preview, with its issues, suggestions and traqfreq's ladder proposals."""
        return read_tags(lambda c: proposals.albums(c, group, value, limit, offset))

    # --- T40, cut-over 5: Fix in Plex for albums' genre fields (plan, apply, batches, undo) -------------------------
    # Every write is refused (409) until the tags cut-over is owned; a bad request is 400; Plex's refusal 502.
    def _tf(fn):
        try:
            return fn()
        except playlog.StepRefused as e:
            raise HTTPException(409, str(e))
        except tagfix.NotFound as e:
            raise HTTPException(404, str(e))
        except tagfix.BadRequest as e:
            raise HTTPException(400, str(e))
        except playlog.StepFailed as e:
            raise HTTPException(502, str(e))
        except tags.NoTags as e:
            raise HTTPException(404, f"jimbo-dj's database has no tag tables ({e})")

    @app.get("/api/tags/fix/plan")
    def tags_fix_plan(kinds: str = "", albums: str = "", files: str = "") -> dict:
        """Fix in Plex's preview (jimbo-dj's tagwrite.plan): every album these kinds of fix would change (only the
        albums named, if any), its Plex genres now and after, each change, and the digest Apply needs. T41: with
        ``files=1`` also each track file whose genre tag would change (as the last file_tags read saw it), and whether
        the files can be written (MUSIC_MOUNT_MODE=rw). Read-only."""
        return read_tags(lambda c: tagfix.plan(c, settings, kinds or None, albums or None, files))

    @app.post("/api/tags/fix/apply")
    def tags_fix_apply(body: dict | None = None) -> dict:
        """Apply the preview (``{kinds, albums?, files?, digest, reason}``): only once the tags cut-over is owned, only
        while the plan still has the digest. Each album checked in Plex, its genre field changed and locked; with
        ``files`` (only with MUSIC_MOUNT_MODE=rw) each previewed file checked and its genre tag changed; one batch."""
        return _tf(lambda: tagfix.apply(settings, body or {}))

    @app.get("/api/tags/fix/batches")
    def tags_fix_batches(limit: int = 20) -> dict:
        """The latest Fix in Plex batches, newest first: each album before and after, who applied it, why, undone."""
        return tagfix.batches(settings, max(1, min(limit, 100)))

    @app.post("/api/tags/fix/batches/{batch}/undo")
    def tags_fix_undo(batch: str, body: dict | None = None) -> dict:
        """Undo one batch (``{reason}``): its albums' genres and lock put back, newest first per album."""
        return _tf(lambda: tagfix.undo(settings, batch, _reason(body)))

    # --- T41: the file_tags read and cut-over 5's gate ---------------------------------------------------------

    @app.get("/api/tags/files")
    def tags_files() -> dict:
        """The file_tags read (file_tags.state): its time (jimbo-dj's SCHEDULE_FILE_TAGS), next and last runs, what
        traqfreq's file_tags holds, and whether the files can be written (MUSIC_MOUNT_MODE)."""
        return file_tags.state(settings)

    @app.post("/api/tags/files/run")
    def tags_files_run(body: dict | None = None) -> dict:
        """Read the files' genre tags now (``{reason}``): only once tags is owned and the music is mounted; reads the
        files, writes only file_tags. 409 when refused. Logged in ``runs``."""
        return _tf(lambda: file_tags.run(settings, _reason(body)))

    @app.get("/api/tags/gate")
    def tags_gate_c5(fresh: bool = False) -> dict:
        """The gate of cut-over 5 (c5_gate): a week with jimbo-dj's tag tables unmoved, a file_tags read every day,
        one batch previewed, applied and undone with Plex the same afterwards, and the P4 gate. Read-only. 409 before
        the copy."""
        if (hit := kept("c5", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        def p4(conn):
            return tags_gate.compare(ladder_value(conn)["check"], tracks_value(conn), proposals_value(conn)["check"])
        if not tagfix.is_owned(settings):
            raise HTTPException(409, f"the {tagfix.CUTOVER} cut-over isn't owned yet: nothing to gate")
        try:
            result = read_tags(p4)
        except HTTPException as e:
            result = {"passed": False, "checks": [{"check": "p4", "passed": False, "error": str(e.detail)}]}
        try:
            return c5_gate.check(settings, p4_result=result)
        except LookupError as e:
            raise HTTPException(409, str(e))

    # --- T23: a page per tag, the genre map, movements, and the P4 gate ---------------------------------------

    def ladder_value(conn) -> dict:
        return store.cached(settings.data_dir, "tags.ladder", tags.cache_key(conn), lambda: tags.overview(conn))[0]

    def tracks_value(conn) -> dict:
        return store.cached(settings.data_dir, "tags.tracks", tags.track_check_key(conn),
                            lambda: tags.track_check(conn))[0]

    def proposals_value(conn) -> dict:
        return store.cached(settings.data_dir, "tags.proposals", proposals.cache_key(conn),
                            lambda: proposals.inbox(conn))[0]

    @app.get("/api/tags/map")
    def tags_map() -> dict:
        """The whole ladder as lines, one per broad tag, its tags as stations on their rungs; the tags with no
        broad tag; and the movements (movements.json), which change no ladder and no count. Cached."""
        def run(conn):
            value, info = store.cached(settings.data_dir, "tags.map", tagpages.map_key(conn),
                                       lambda: tagpages.overview(conn))
            return {**value, "cache": info}
        return read_tags(run)

    @app.get("/api/tags/tag/{key:path}")
    def tags_tag(key: str) -> dict:
        """One tag: its ladders up to the broad tag, its children, its spellings and the rules that made it, its
        numbers (albums, artists, tracks, plays, sound) and the movements naming it."""
        def run(conn):
            def build():
                lib, lad = tags._ready(conn)
                return tagpages.tag(conn, key, settings.tz, tagpages.movements(lib, lad))
            # TX4: cached per data stamp (the map's and HISTORY's), one row per tag.
            value, info = store.cached(settings.data_dir, f"tags.tag:{jd_norm(key)}",
                                       tagpages.page_key(conn, settings.tz), build)
            return {**value, "cache": info}
        return read_tags(run)

    def jd_norm(key: str) -> str:
        from .vendor import jimbodj_tags
        return jimbodj_tags.norm(key)

    @app.get("/api/tags/style/{name:path}")
    def tags_style(name: str, limit: int = 50, offset: int = 0, also: str | None = None,
                  artist_key: int | None = None, album_key: int | None = None) -> dict:
        """TX4: an analyzer style's page: the live tracks keeping it, its plays, the genre it names (a tag in use
        opens that tag's page), the styles kept together, its artists and albums."""
        return read_tags(lambda c: tagpages.sound_tag(c, "style", name, settings.tz, limit, offset, also or None,
                                                      artist_key, album_key))

    @app.get("/api/tags/mood/{name:path}")
    def tags_mood(name: str, limit: int = 50, offset: int = 0, also: str | None = None,
                  artist_key: int | None = None, album_key: int | None = None) -> dict:
        """TX4: an analyzer mood's page: the live tracks whose analysis keeps it, its plays, the moods kept
        together, its artists and albums."""
        return read_tags(lambda c: tagpages.sound_tag(c, "mood", name, settings.tz, limit, offset, also or None,
                                                      artist_key, album_key))

    @app.get("/api/tags/spelling/{raw:path}")
    def tags_spelling(raw: str) -> dict:
        """TX4: a Plex spelling: the tag it makes (``opens``: its page at the spelling), or, for a junk spelling,
        its albums, artists and tracks and the rule that drops it."""
        return read_tags(lambda c: tagpages.spelling(c, raw))

    @app.get("/api/tags/spelled")
    def tags_spelled(raw: str, of: str = "albums", limit: int = 50, offset: int = 0) -> dict:
        """TX4: the albums, artists or live tracks a Plex spelling is on (the spelling's numbers' rows)."""
        def run(conn):
            q = tagpages.spelling_rows(conn, raw, of)
            page, lim, off = tags._page(q["rows"], limit, offset)
            return {"raw": raw, "of": of, "rule": tagpages.RULES["spelling"], "total": len(q["rows"]),
                    "limit": lim, "offset": off, "items": page}
        return read_tags(run)

    @app.get("/api/tags/tracks")
    def tags_tracks(tag: str, sort: str = "plays", limit: int = 50, offset: int = 0, artist_key: int | None = None,
                    album_key: int | None = None) -> dict:
        """The live tracks carrying a tag (jimbo-dj's per-track rule), each with its counted plays; PX (TX3): one
        artist's or one album's."""
        return read_tags(lambda c: tagpages.tag_tracks(c, tag, sort, limit, offset, settings.tz, artist_key, album_key))

    @app.get("/api/tags/compare")
    def tags_compare() -> dict:
        """The P4 gate: check 1 (the ladder's check), check 2 (the per-track check) and check 3 (the inbox's
        check), each as its own endpoint answers it, and whether all three passed."""
        def run(conn):
            lad, trk, prop = ladder_value(conn), tracks_value(conn), proposals_value(conn)
            return tags_gate.compare(lad["check"], trk, prop["check"])
        return read_tags(run)

    # --- T24: PLAYLISTS, the Junction preview (P5), read-only -----------------------------------------------

    def read_playlists(fn):
        def run(conn):
            try:
                return fn(conn)
            except playlists.NoPlaylists:
                raise HTTPException(404, "jimbo-dj's database has no saved_playlists table")
            except playlists.NotFound as e:
                raise HTTPException(404, str(e))
            except (ValueError, TypeError) as e:
                raise HTTPException(400, str(e))
        return read_legacy(run)

    def tree_query(request: Request) -> str:
        """The tree's URL form, as jimbo-dj writes it (b=…&n=…&per=…&shuffle=…), without traqfreq's own params."""
        return urlencode([(k, v) for k, v in request.query_params.multi_items() if k in ("b", "n", "per", "shuffle")])

    @app.get("/api/playlists")
    def playlists_list() -> dict:
        """Every playlist jimbo-dj saved (saved_playlists), by kind, each with its three switches (Plex is
        jimbo-dj's in_plex; Jellyfin and Navidrome are off until P6), each with how many of the stored tracks have a
        copy on that server (P3's matches, T25). Read-only: nothing is pushed anywhere."""
        return read_playlists(lambda c: playlists.listing(c, settings.data_dir, settings.plex_roots))

    @app.get("/api/playlists/lines")
    def playlists_lines(request: Request) -> dict:
        """Any tree in jimbo-dj's URL form (``b=style:punk,!mood:sad~20&n=60``): its lines, each condition's and
        each line's count of live tracks, counted with jimbo-dj's rules, and the total. Nothing is saved."""
        return read_playlists(lambda c: playlists.lines_from_query(c, tree_query(request), settings.tz))

    @app.get("/api/playlists/lines/rows")
    def playlists_lines_rows(request: Request, line: str, path: str = "", limit: int = 50, offset: int = 0) -> dict:
        """The tracks behind a line's count, or one condition's (``path``: all.0, all.1.any.0), for a URL tree."""
        return read_playlists(lambda c: playlists.line_rows(c, playlists.rules.from_query(tree_query(request)), line, path,
                                                            limit, offset, settings.tz))

    # --- T28: the P5 gate, traqfreq's side (jimbo-dj's is asked only by scripts/p5_gate.py) ------------------

    @app.get("/api/playlists/compare")
    def playlists_compare_all() -> dict:
        """The P5 gate card: the ten trees (saved ones with a tree, then p5_trees.json), each with its lines'
        numbers and what it picks now, which kinds of condition they use between them, and the saved list check 3
        compares. jimbo-dj's side is asked by scripts/p5_gate.py only."""
        return read_playlists(lambda c: playlists_compare.compare(c, settings.tz))

    @app.get("/api/playlists/compare/stamp")
    def playlists_compare_stamp() -> dict:
        """The data stamp both sides' answers depend on; the gate script asks a tree again once if it moves."""
        return read_playlists(lambda c: {"stamp": playlists_compare.stamp(c)})

    @app.get("/api/playlists/compare/trees/{i}")
    def playlists_compare_tree(i: int) -> dict:
        """traqfreq's answer for gate tree i, in the shape of jimbo-dj's POST /api/rules/preview, with its tree."""
        return read_playlists(lambda c: playlists_compare.tree(c, i, settings.tz))

    # --- T37, cut-over 4: saving from the Junction, the three switches, the log and undo ---------------------------
    # Every write is refused (409) until the playlists cut-over is owned; a bad request is 400; a server's refusal 502.
    def _pw(fn):
        try:
            return fn()
        except playlog.StepRefused as e:
            raise HTTPException(409, str(e))
        except playlist_writes.NotFound as e:
            raise HTTPException(404, str(e))
        except playlist_writes.BadRequest as e:
            raise HTTPException(400, str(e))
        except playlog.StepFailed as e:  # T38: a server refused or didn't answer a push (its words, no secret)
            raise HTTPException(502, str(e))
        except LookupError as e:
            raise HTTPException(503, str(e))

    @app.post("/api/junction/save")
    def junction_save(body: dict | None = None) -> dict:
        """Save what the Junction picks now (``{query, name?, n?, from?, servers?, reason}``): jimbo-dj's Make a
        playlist for a rules tree, written to traqfreq's copy. The same name again replaces it, keeping its switches."""
        return _pw(lambda: playlist_writes.save(settings, body or {}))

    @app.get("/api/playlists/log")
    def playlists_log(limit: int = 50) -> dict:
        """The newest saves, switch changes and undos, each with its reason, before and after."""
        return _pw(lambda: playlist_writes.log(settings, None, limit))

    @app.post("/api/playlists/log/{log_id}/undo")
    def playlists_undo(log_id: int, body: dict | None = None) -> dict:
        """Undo one save or switch change (``{reason}``): the playlist or the switch as it was before."""
        return _pw(lambda: playlist_writes.undo(settings, log_id, _reason(body)))

    @app.put("/api/playlists/{ref}/servers/{server}")
    def playlists_switch(ref: str, server: str, body: dict | None = None) -> dict:
        """One of a playlist's or mix's three switches (``{on, reason}``), stored in playlist_servers. Pushed apart."""
        return _pw(lambda: playlist_writes.set_switch(settings, ref, server, bool((body or {}).get("on")),
                                                      _reason(body)))

    # --- T38, cut-over 4: pushing to Plex, Jellyfin and Navidrome, previewed, logged and undone like the rest --------
    @app.get("/api/playlists/pushes/due")
    def playlists_due() -> dict:
        """Which switches wait for a push (on and never pushed, saved since, failed; off but still on the server)."""
        return _pw(lambda: playlist_push.due(settings))

    # --- T39, cut-over 4: the six playlist jobs (mixes, On this day, Keep fresh, re-clustering) and the gate -----------
    @app.get("/api/playlists/jobs")
    def playlists_jobs() -> dict:
        """Each job with jimbo-dj's label and time, its next and last run; whether the thread is on (TRAQFREQ_PLAYLIST_JOBS)."""
        return playlist_jobs.state(settings)

    @app.post("/api/playlists/jobs/runs/{run_id}/undo")
    def playlists_job_undo(run_id: int, body: dict | None = None) -> dict:
        """Undo one job run (``{reason}``): its saves, switches and pushes newest first, its mix rows, the cluster run."""
        return _pw(lambda: playlist_jobs.undo_run(settings, run_id, _reason(body)))

    @app.post("/api/playlists/jobs/{job}")
    def playlists_job_run(job: str, body: dict | None = None) -> dict:
        """Run one job now (``{reason}``): build and save on traqfreq's copy, then push what it saved as its switches say.
        Re-clustering can take minutes on the whole library."""
        return _pw(lambda: playlist_jobs.run(settings, job, _reason(body)))

    @app.get("/api/playlists/gate")
    def playlists_gate(fresh: bool = False) -> dict:
        """The gate of cut-over 4 (c4_gate): a week with jimbo-dj's playlist tables unmoved, the jobs every day, pushes
        to all three servers every day, nothing pushed that a switch didn't name, every push undoable and one undone and
        redone, and the P5 trees (scripts/p5_gate.py). Read-only. 409 before the copy."""
        if (hit := kept("c4", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        try:
            return c4_gate.check(settings)
        except LookupError as e:
            raise HTTPException(409, str(e))

    @app.get("/api/playlists/{ref}/servers/{server}/preview")
    def playlists_push_preview(ref: str, server: str) -> dict:
        """What a push to this server would do (its switch decides: push or take off): found and missing tracks, the
        server's list now, what goes out, and the digest the push needs. GET requests to the server only."""
        return _pw(lambda: playlist_push.preview(settings, ref, server))

    @app.post("/api/playlists/{ref}/servers/{server}/push")
    def playlists_push(ref: str, server: str, body: dict | None = None) -> dict:
        """Push as previewed (``{digest, reason}``): refused when the plan changed since the preview. Logged with the
        server's list before it; undone through the playlist's log."""
        b = body or {}
        return _pw(lambda: playlist_push.push(settings, ref, server, _reason(b), str(b.get("digest") or "")))

    @app.get("/api/playlists/{ref}/log")
    def playlists_one_log(ref: str, limit: int = 50) -> dict:
        return _pw(lambda: playlist_writes.log(settings, ref, limit))

    @app.get("/api/playlists/{ref}")
    def playlists_one(ref: str, limit: int = 50, offset: int = 0) -> dict:
        """One saved playlist (slug or id): its switches, the tracks jimbo-dj stored (play order) and, when it has
        a tree, its lines with their counts."""
        return read_playlists(lambda c: playlists.playlist(c, ref, limit, offset, settings.tz, settings.data_dir,
                                                           settings.plex_roots))

    @app.get("/api/playlists/{ref}/copies")
    def playlists_one_copies(ref: str, server: str, missing: bool | None = None, limit: int = 50,
                             offset: int = 0) -> dict:
        """The stored tracks behind a switch's copies (T25): each with whether that server has a copy and, if not,
        why (removed, no snapshot, or P3's reason). ``missing=true``: only those without one."""
        return read_playlists(lambda c: playlists.copy_rows(c, ref, server, missing, limit, offset, settings.data_dir,
                                                            settings.plex_roots))

    @app.get("/api/playlists/{ref}/rows")
    def playlists_one_rows(ref: str, line: str = "", path: str = "", which: str = "count", limit: int = 50,
                           offset: int = 0) -> dict:
        """The tracks behind one of a saved playlist's numbers: a line's matches or one condition's (``path``), or
        (``which``, T25) what the line got, its pool (available), what Never in mixes left out, or every pick."""
        def run(c):
            if which == "count":
                return playlists.playlist_rows(c, ref, line, path, limit, offset, settings.tz)
            tree = playlists.tree_of(playlists._get(c, ref))
            if not tree:
                raise playlists.NotFound("this playlist has no lines")
            return junction.rows(c, tree, line, which, path, limit, offset, settings.tz)
        return read_playlists(run)

    # --- T25: the Junction, any tree in jimbo-dj's URL form ------------------------------------------------

    @app.get("/api/junction")
    def junction_preview(request: Request) -> dict:
        """What a tree (``b=…&n=…&per=…&shuffle=…``) picks now, with jimbo-dj's rules.build: per line its count,
        share, got and available, the union's total, and every picked track with the line that took it (pick
        order until T27's flow). Nothing is saved or pushed."""
        return read_playlists(lambda c: junction.build_from_query(c, tree_query(request), settings.tz))

    @app.get("/api/junction/rows")
    def junction_rows(request: Request, line: str = "", which: str = "count", path: str = "", limit: int = 50,
                      offset: int = 0) -> dict:
        """The tracks behind one of the Junction's numbers (``which``: count, got, available, banned, picked)."""
        return read_playlists(lambda c: junction.rows(c, playlists.rules.from_query(tree_query(request)), line, which,
                                                      path, limit, offset, settings.tz))

    # --- T26: movements, rooted to roaming (new in traqfreq; a preview, not part of the gate) ---------------

    @app.get("/api/junction/reach")
    def junction_reach(request: Request) -> dict:
        """How far each line of a tree could reach if it followed its tag: the style conditions it follows and four
        stops (rooted, ladder, movement, roaming), each with its count of live tracks and the tags it takes in. A
        preview only: the Junction's numbers don't move, nothing is picked or saved."""
        return read_playlists(lambda c: reach.reach_from_query(c, tree_query(request), settings.tz))

    @app.get("/api/junction/reach/rows")
    def junction_reach_rows(request: Request, line: str, stop: str, which: str = "count", limit: int = 50,
                            offset: int = 0) -> dict:
        """The tracks behind a stop's number: all it matches (count) or only those the rooted line doesn't (added)."""
        return read_playlists(lambda c: reach.rows(c, playlists.rules.from_query(tree_query(request)), line, stop, which,
                                                   limit, offset, settings.tz))

    # --- T28: the Ask box, words to a line (jimbodj-text, and Ollama when it's on) -------------------------

    @app.get("/api/junction/ask")
    def junction_ask(q: str = "") -> dict:
        """A few words to lines for the Junction: typed facet:value parts, the words by sound (jimbodj-text's CLAP
        vector against every track's) and, when it's on, by Ollama. Each line has its count and URL form."""
        return read_playlists(lambda c: ask.ask(c, q, settings.text_url, settings.ollama_url, settings.ollama_model,
                                                app.state.ask_transport, settings.tz))

    @app.get("/api/junction/ask/rows")
    def junction_ask_rows(q: str, style: str = "", limit: int = 50, offset: int = 0) -> dict:
        """The rows behind the sound side's numbers: the tracks nearest the words, closest first, each with its
        score; with ``style``, only those that style is on."""
        def run(c):
            try:
                return ask.near_rows(c, q, settings.text_url, app.state.ask_transport, limit, offset, style)
            except ask.prompt.Unavailable as e:
                raise HTTPException(503, str(e))
            except LookupError as e:
                raise HTTPException(404, str(e))
        return read_playlists(run)

    # T31c: the jimbo-ui config page's look (app-wide; traqfreq has no sign-in, jimbo-ui.json auth "none").
    @app.get("/api/theme")
    def theme_get() -> dict:
        return {"theme": brand.get_theme(settings.data_dir), "faviconUrl": brand.favicon_url(settings.data_dir)}

    @app.put("/api/theme")
    async def theme_put(request: Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "Send the theme as JSON.")
        try:
            return {"theme": brand.set_theme(settings.data_dir, body.get("theme") if isinstance(body, dict) else None)}
        except brand.BrandError as e:
            raise HTTPException(400, str(e))

    @app.delete("/api/theme")
    def theme_reset() -> dict:
        brand.reset_theme(settings.data_dir)
        return {"ok": True}

    @app.get("/api/brand/favicon")
    def favicon_get():
        found = brand.favicon(settings.data_dir)
        if not found:
            raise HTTPException(404, "No uploaded favicon.")
        return FileResponse(found[0], media_type=found[1])

    @app.put("/api/brand/favicon")
    async def favicon_put(request: Request) -> dict:
        data = await request.body()
        try:
            brand.set_favicon(settings.data_dir, request.headers.get("content-type", ""), data)
        except brand.BrandError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.delete("/api/brand/favicon")
    def favicon_delete() -> dict:
        brand.remove_favicon(settings.data_dir)
        return {"ok": True}

    @app.get("/api/modules")
    def modules() -> dict:
        """Each module, in nav order, with whether it is switched on: TRAQFREQ_MODULES, or (T45) its switch on SETUP
        for a module that has one (DISCOVER), with when and why it was set."""
        return modules_mod.listing(settings)

    @app.post("/api/modules/{module}")
    def modules_switch(module: str, body: dict | None = None) -> dict:
        """T45: switch a module on or off (``{on, reason}``), logged in ``runs`` (``module_switch``) with how to switch
        it back. 400 for a module without a switch, without a reason or without ``on``."""
        b = body or {}
        if not isinstance(b.get("on"), bool):
            raise HTTPException(400, "on must be true or false")
        try:
            return modules_mod.switch(settings, module, b["on"], str(b.get("reason") or ""))
        except modules_mod.Refused as e:
            raise HTTPException(400, str(e))

    # --- T42, cut-over 6: the one scheduler, each job on or off, Run now, the log page and the gate ---------------
    def _job(fn):
        try:
            return fn()
        except (playlog.StepRefused, scheduler.Busy) as e:
            raise HTTPException(409, str(e))
        except playlist_writes.NotFound as e:
            raise HTTPException(404, str(e))
        except playlist_writes.BadRequest as e:
            raise HTTPException(400, str(e))

    @app.get("/api/jobs")
    def jobs_state() -> dict:
        """traqfreq's scheduler (scheduler.state): on or off (TRAQFREQ_SCHEDULER), what's running, each job it runs at
        jimbo-dj's time (on or off, next and last runs, its cut-over), the jobs named for P7, and jimbo-dj's own
        scheduler as its database shows it (read-only)."""
        return scheduler.state(settings)

    @app.get("/api/jobs/gate")
    def jobs_gate(fresh: bool = False) -> dict:
        """The gate of cut-over 6 (c6_gate): a week with jimbo-dj's scheduler off, the cut-overs the jobs need owned,
        every job's runs in traqfreq's log and none missed, every run with its reason and undo. Read-only.
        ``scripts/c6_gate.py --url`` prints it."""
        if (hit := kept("c6", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        return c6_gate.check(settings)

    @app.post("/api/jobs/{job}/run")
    def jobs_run(job: str, body: dict | None = None) -> dict:
        """Run now (``{reason}``): one job in the background, logged in ``runs`` by the job itself. 409 without a
        reason or while another job is running; 400 for a job named for P7."""
        return _job(lambda: scheduler.run_now(settings, job, _reason(body)))

    @app.post("/api/jobs/{job}")
    def jobs_switch(job: str, body: dict | None = None) -> dict:
        """Switch one job on or off (``{enabled, reason}``), logged in ``runs`` (``job_switch``) with how to switch it
        back."""
        b = body or {}
        if not isinstance(b.get("enabled"), bool):
            raise HTTPException(400, "enabled must be true or false")
        return _job(lambda: scheduler.set_enabled(settings, job, b["enabled"], _reason(b)))

    @app.get("/api/runs")
    def runs_log(limit: int = 50, offset: int = 0, job: str | None = None, failed: bool = False) -> dict:
        """The log page: every run in ``runs`` (each job, sync, import, push, fix, switch and undo), newest first,
        ``limit`` at a time from ``offset``, one ``job``'s or only the ``failed`` ones; with each job's count."""
        return scheduler.runs_log(settings, limit=limit, offset=offset, job=job or None, failed=failed)

    # --- T44, cut-over 7: the nightly backups, their restore check, the restore on the laptop and the gate ----------
    @app.get("/api/backups")
    def backups_list() -> dict:
        """Every kept backup (newest first, why it's kept, each file's size and check), the newest run (latest.json)
        and the newest restore on the laptop; the backup job as the scheduler shows it."""
        return backups.listing(settings) | {"job": scheduler.job_state(settings, "backup")}

    @app.get("/api/backups/gate")
    def backups_gate(fresh: bool = False) -> dict:
        """The gate of cut-over 7 (c7_gate): a week of backups, kept as planned, last night's checking again, and a
        restore on the laptop with the P1–P5 numbers equal. Read-only. ``scripts/c7_gate.py --url`` prints it."""
        if (hit := kept("c7", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        return c7_gate.check(settings)

    @app.post("/api/backups/restores")
    def backups_restored(body: dict | None = None) -> dict:
        """The record of a restore on the laptop (``scripts/c7_gate.py``): ``{backup, restore, gates, reason, host}``,
        logged as a ``backup_restore`` run. It changes nothing else."""
        def record():
            out = backups.record_restore(settings, body or {})
            gatecache.forget(settings.data_dir)  # cut-over 7's gate counts this restore: asked again on the next read
            return out
        return _step(record)

    @app.get("/api/backups/{bid}/check")
    def backups_check(bid: str) -> dict:
        """The restore check again on one kept backup: sha256, integrity and counts as its manifest says."""
        if backups.manifest(settings.data_dir, bid) is None:
            raise HTTPException(404, f"no backup {bid!r}")
        return backups.check(settings.data_dir, bid)

    @app.get("/api/backups/{bid}/{name}")
    def backups_file(bid: str, name: str):
        """One kept backup's file (library.sqlite, traqfreq.sqlite or manifest.json), for a restore on the laptop
        over Tailscale (a closed file: nothing opens the live databases)."""
        p = backups.file_path(settings.data_dir, bid, name)
        if p is None:
            raise HTTPException(404, f"no {name!r} in backup {bid!r}")
        return FileResponse(p, filename=f"traqfreq-{bid}-{name}")

    # --- T75 (P8): jimbo-dj's retirement (traqfreq.retire; the step itself is traqfreq-cutover retire) ------------
    app.state.gate_answers = lambda: retire.gate_answers(app)

    @app.get("/api/retire")
    def retire_state() -> dict:
        """Retired or not, when and why, jimbo-dj's final archive, the leftover tables copied, where traqfreq reads
        from, and the gates passed by hand. Read-only."""
        out = retire.state(settings)
        if out.get("archive"):
            out["archive_check"] = retire.archive_ok(settings.data_dir, out["archive"]["folder"])
        return out

    @app.get("/api/retire/gate")
    def retire_gate(fresh: bool = False) -> dict:
        """The P8 gate "jimbo-dj off for a week": every cut-over owned, jimbo-dj's file unchanged for 7 days with no
        connection open, every switch-off check clean, every gate passed (c1–c7 and DISCOVER's asked now; P5's by
        hand). Frozen once retired. Read-only. ``scripts/p8_gate.py --url`` prints it."""
        if (hit := kept("p8", fresh)) is not None:  # the hourly answer (gatecache), unless ?fresh=1
            return hit
        retired = own.retired(settings.data_dir) is not None
        return retire.gate(settings, {} if retired else retire.gate_answers(app))

    plexsync.start_watcher(settings)  # T30: only when TRAQFREQ_WATCH=on; writes only once plex is owned
    # T42: one scheduler for every job traqfreq has taken over (the nightly sync, the six playlist jobs, file_tags), at
    # jimbo-dj's times; TRAQFREQ_SCHEDULER=off stops it. Nothing runs before a job's cut-over is copied.
    scheduler.start(settings)
    # Every gate's answer built once an hour, so SETUP's cards don't wait on them (TRAQFREQ_GATE_CACHE=off stops it).
    gatecache.start(app, settings)

    if (settings.web_dir / "index.html").is_file():
        app.mount("/", SPAStaticFiles(directory=settings.web_dir, html=True), name="web")

    return app


class SPAStaticFiles(StaticFiles):
    """Serves the built web app; unknown non-API paths fall back to index.html (client routes)."""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api/") or path == "api":
                raise
            return await super().get_response("index.html", scope)
