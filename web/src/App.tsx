import { lazy, Suspense, useEffect, useState } from 'react';
import { BrowserRouter, Link, Route as RouterRoute, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { HistoryIcon, LibraryIcon, MapIcon, MenuIcon, SettingsIcon, TagsIcon, type LucideIcon } from 'lucide-react';
import { AppShell, TopBarButton, type ShellTab } from '@/app/AppShell';
import { JumpMenu, SearchIcon } from '@/components/ui/overlays';
import { useApplyBrand } from '@/lib/useBrand';
import { t, type StringKey } from './copy/t';
import { useModules, type ModuleSwitch } from './app/api';
import { navModules, phoneModules } from './app/nav';
import type { ModuleId } from './app/modules';
import { MODULE_PATH, parseRoute, usePath, type Route } from './app/route';
import { History } from './pages/History';
import { HistoryCompare } from './pages/HistoryCompare';
import { HistoryImports } from './pages/HistoryImports';
import { HistoryCounted } from './pages/HistoryCounted';
import { HistoryRows } from './pages/HistoryRows';
import { NumberPage } from './pages/NumberPage';
import { HistoryTop } from './pages/HistoryTop';
import { HistoryWrapped } from './pages/HistoryWrapped';
import { HistoryYears } from './pages/HistoryYears';
import { Library } from './pages/Library';
import { LibraryRows } from './pages/LibraryRows';
import { LibraryCompare } from './pages/LibraryCompare';
import { Junction, Playlist, PlaylistCopies, PlaylistRows, Playlists, ReachRows } from './pages/Playlists';
import { AskRows } from './pages/JunctionAsk';
import { LibraryAlbum, LibraryArtist, LibraryList, LibraryPlays, LibraryTrack } from './pages/LibraryEntities';
import { MapHome } from './pages/MapHome';
import { ModulePage } from './pages/ModulePage';
import { NotFound } from './pages/NotFound';
import { Search } from './pages/Search';
import { Setup } from './pages/Setup';
import { TagAlbumRows, TagArtistRows, TagList, Tags } from './pages/Tags';
import { TagAlbum, TagTrack } from './pages/TagsTracks';
import { ProposalAlbums, Proposals } from './pages/TagsProposals';
import { GenreMap, TagPage, TagTrackRows } from './pages/TagsGenre';
import { SoundTag, SpellingTag } from './pages/TagsKinds';
import { ServerCopies, ServerMatches, SetupServers } from './pages/Servers';
import { SetupLog } from './pages/Jobs';
import { Discover, DiscoverRowsPage, StoryPage } from './pages/Discover';
import { TracksPageView, UnownedPageView, WishlistPageView } from './pages/DiscoverParts';
import { NeighboursPageView } from './pages/DiscoverNeighbours';

// The jimbo-ui config page (themes, every look, the Style guide) is most of the bundle: loaded when opened.
const JimboConfig = lazy(() => import('./pages/JimboConfig').then((m) => ({ default: m.JimboConfig })));

export function App() {
  return <Shell />;
}

/** T31c: the providers (React Query for jimbo-ui's theme, BrowserRouter: the URL holds the view) around the frame. */
export function Shell() {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <Routes>
          {/* The jimbo-ui config page (J6, P5; auth "none": open to anyone using the app). Its Style guide replaced /kit. */}
          <RouterRoute path="/jimbo-ui" element={<Frame config />} />
          <RouterRoute path="*" element={<Frame />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

function pageTitle(route: Route, config: boolean): string {
  if (config) return t('jimbo.title');
  if (route.page === 'map') return t('map.title');
  if (route.page === 'search') return t('search.title');
  if (route.page === 'module') return t(`module.${route.module}` as StringKey);
  return t('notFound.title');
}

const TAB_ICON: Record<ModuleId, LucideIcon> = { L: LibraryIcon, H: HistoryIcon, T: TagsIcon, D: MapIcon, M: MapIcon, F: MapIcon, S: SettingsIcon };

/** The dock and the desktop tabs (L1, L3): LIBRARY, up to two switched-on modules, the map, SETUP. Off modules leave no
 *  trace (L2). On desktop AppShell shows the same tabs without the map (the name in the bar goes home). */
export function shellTabs(modules: ModuleSwitch[]): ShellTab[] {
  const ms = phoneModules(modules);
  const tab = (m: ModuleId): ShellTab => {
    const Icon = TAB_ICON[m];
    return { to: MODULE_PATH[m], label: t(`module.${m}` as StringKey), icon: <Icon size={24} />, also: m === 'S' ? ['/jimbo-ui'] : undefined };
  };
  return [...ms.slice(0, -1).map(tab), { to: '/', label: t('nav.map'), icon: <MapIcon size={24} /> }, tab('S')];
}

/** N7 / F2: when more lines are on than the dock's five hold, a top-bar ☰ lists every switched-on line in nav order (L1). */
function LinesMenu({ modules, route }: { modules: ModuleSwitch[]; route: Route }) {
  const all = navModules(modules);
  if (all.length <= phoneModules(modules).length) return null;
  return (
    <JumpMenu label={t('nav.label')} align="end"
      items={[{ label: t('nav.map'), to: '/', current: route.page === 'map' },
        ...all.map((m) => ({ label: t(`module.${m}` as StringKey), to: MODULE_PATH[m], current: route.page === 'module' && route.module === m }))]}
      trigger={(p) => <TopBarButton label={t('nav.label')} {...p}><MenuIcon size={18} /></TopBarButton>} />
  );
}

/** The frame: jimbo-ui's AppShell with the accent (yellow) top bar and the dock; every page is on jimbo-ui (T31f). */
function Frame({ config = false }: { config?: boolean }) {
  useApplyBrand();
  const [path] = usePath();
  const [modules, known] = useModules();
  let route = parseRoute(path);
  // An off module leaves no trace (L2): its page doesn't exist. Wait for the switches before saying so.
  const waiting = route.page === 'module' && !known && !['L', 'S'].includes(route.module);
  if (route.page === 'module') {
    const id = route.module;
    if (known && !modules.find((m) => m.id === id)?.on) route = { page: 'notFound' };
  }

  useEffect(() => {
    document.title = `${pageTitle(route, config)} · ${t('title.suffix')}`;
  });

  const r = route;
  const query = path.replace(/^[^?]*/, '');
  const playlists = r.page === 'module' && r.module === 'L' && PLAYLIST_SUBS.includes(r.sub ?? '');
  return (
    <AppShell tabs={shellTabs(modules)} bar="accent"
      actions={<>
        <LinesMenu modules={modules} route={r} />
        <TopBarButton label={t('nav.search')} asChild><Link to="/search"><SearchIcon /></Link></TopBarButton>
      </>}>
      {config && <Suspense><JimboConfig /></Suspense>}
      {!config && r.page === 'map' && <MapHome modules={modules} />}
      {!config && r.page === 'search' && <Search />}
      {!config && r.page === 'module' && ['M', 'F'].includes(r.module) && !waiting && <ModulePage module={r.module as 'M' | 'F'} />}
      {!config && r.page === 'module' && r.module === 'D' && r.sub !== 'number' && !waiting && <DiscoverPage sub={r.sub} metric={r.ref} query={query} />}
      {!config && r.page === 'module' && r.sub === 'number' && r.ref && (waiting ? <div aria-busy="true" /> : <NumberPage key={r.ref + query} metric={r.ref} query={query} />)}
      {!config && r.page === 'module' && r.sub !== 'number' && r.module === 'S' && <SetupPage sub={r.sub} modules={modules} query={query} />}
      {!config && r.page === 'module' && r.sub !== 'number' && r.module === 'T' && (waiting ? <div aria-busy="true" /> : <TagsPage sub={r.sub} entityKey={r.key} tag={r.tag} query={query} />)}
      {!config && r.page === 'module' && r.sub !== 'number' && r.module === 'H' && (waiting ? <div aria-busy="true" /> : <HistoryPage sub={r.sub} query={query} />)}
      {!config && playlists && <PlaylistsPage sub={r.sub} playlistRef={r.ref} query={query} />}
      {!config && r.page === 'module' && r.sub !== 'number' && r.module === 'L' && !playlists && <LibraryPage sub={r.sub} entityKey={r.key} query={query} />}
      {!config && r.page === 'notFound' && <NotFound />}
    </AppShell>
  );
}

/** T46: DISCOVER's pages: new releases and the journey, a story, the rows behind a number. */
function DiscoverPage({ sub, metric, query }: { sub?: string; metric?: string; query: string }) {
  if (sub === 'story') return <StoryPage key={query} query={query} />;
  if (sub === 'rows' && metric) return <DiscoverRowsPage key={metric + query} metric={metric} query={query} />;
  if (sub === 'unowned') return <UnownedPageView />;
  if (sub === 'tracks') return <TracksPageView />;
  if (sub === 'wishlist') return <WishlistPageView />;
  if (sub === 'neighbours') return <NeighboursPageView key={query} query={query} />;
  return <Discover />;
}

/** SETUP's pages (jimbo-ui from T31d): the overview, SERVERS with the rows behind its counts (T15), the log (T42). */
function SetupPage({ sub, modules, query }: { sub?: string; modules: ModuleSwitch[]; query: string }) {
  if (sub === 'log') return <SetupLog query={query} />;
  if (sub === 'servers') return <SetupServers query={query} />;
  if (sub === 'serverCopies') return <ServerCopies query={query} />;
  if (sub === 'serverMatches') return <ServerMatches query={query} />;
  return <Setup modules={modules} />;
}

/** TAGS' pages (T20): the ladder, the albums and artists behind a tag's numbers, the tags behind a summary number;
 *  T21: an album tagged track by track, a track's tags by source; T22: the proposals inbox and its albums. */
function TagsPage({ sub, entityKey, tag, query }: { sub?: string; entityKey?: number; tag?: string; query: string }) {
  if (sub === 'tag' && tag != null) return <TagPage tagKey={tag} />;
  if ((sub === 'style' || sub === 'mood') && tag != null) return <SoundTag key={sub + tag} kind={sub} name={tag} query={query} />;
  if (sub === 'spelling' && tag != null) return <SpellingTag key={tag} raw={tag} />;
  if (sub === 'map') return <GenreMap />;
  if (sub === 'tracks') return <TagTrackRows query={query} />;
  if (sub === 'album' && entityKey != null) return <TagAlbum entityKey={entityKey} query={query} />;
  if (sub === 'track' && entityKey != null) return <TagTrack entityKey={entityKey} />;
  if (sub === 'albums') return <TagAlbumRows query={query} />;
  if (sub === 'artists') return <TagArtistRows query={query} />;
  if (sub === 'list') return <TagList query={query} />;
  if (sub === 'proposals') return <Proposals />;
  if (sub === 'proposalAlbums') return <ProposalAlbums query={query} />;
  return <Tags />;
}

/** HISTORY's pages (jimbo-ui from T31e): the overview and its subpages (rows, Counted once, Years, Wrapped, Top,
 *  the P1 comparison; T34: the imports page). */
function HistoryPage({ sub, query }: { sub?: string; query: string }) {
  if (sub === 'listens') return <HistoryRows query={query} />;
  if (sub === 'counted') return <HistoryCounted />;
  if (sub === 'years') return <HistoryYears query={query} />;
  if (sub === 'wrapped') return <HistoryWrapped query={query} />;
  if (sub === 'top') return <HistoryTop query={query} />;
  if (sub === 'compare') return <HistoryCompare />;
  if (sub === 'imports') return <HistoryImports />;
  return <History />;
}

/** LIBRARY's PLAYLISTS pages (jimbo-ui from T31f): PLAYLISTS (T24), the Junction (T25), rooted to roaming (T26),
 *  the Ask box's nearest tracks (T28). */
const PLAYLIST_SUBS = ['playlists', 'playlist', 'playlistRows', 'junctionRows', 'playlistCopies', 'junction', 'reachRows', 'askRows'];

function PlaylistsPage({ sub, playlistRef, query }: { sub?: string; playlistRef?: string; query: string }) {
  if (sub === 'playlists') return <Playlists />;
  if (sub === 'playlist' && playlistRef) return <Playlist key={playlistRef} slug={playlistRef} />;
  if (sub === 'playlistRows' || sub === 'junctionRows') return <PlaylistRows query={query} />;
  if (sub === 'playlistCopies') return <PlaylistCopies query={query} />;
  if (sub === 'junction') return <Junction query={query} />;
  if (sub === 'reachRows') return <ReachRows query={query} />;
  if (sub === 'askRows') return <AskRows query={query} />;
  return null;
}

/** LIBRARY's pages on jimbo-ui (T31d): the overview, the rows behind a number, the album and artist lists, an album,
 *  an artist, a track, and the listens behind their history numbers (T11), the P2 comparison (T12). */
function LibraryPage({ sub, entityKey, query }: { sub?: string; entityKey?: number; query: string }) {
  if (sub === 'tracks') return <LibraryRows query={query} />;
  if (sub === 'albums' || sub === 'artists') return <LibraryList kind={sub} query={query} />;
  if (sub === 'plays') return <LibraryPlays query={query} />;
  if (sub === 'album' && entityKey != null) return <LibraryAlbum entityKey={entityKey} />;
  if (sub === 'artist' && entityKey != null) return <LibraryArtist entityKey={entityKey} />;
  if (sub === 'track' && entityKey != null) return <LibraryTrack entityKey={entityKey} />;
  if (sub === 'compare') return <LibraryCompare />;
  return <Library />;
}
