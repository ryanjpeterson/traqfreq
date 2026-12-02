/**
 * Theme templates for the config section's Theme tab, in categories:
 * Everyday, Holidays, Countries (by region), Provinces, Sports (NHL, NBA,
 * MLB, NFL, and city tabs for Toronto, Ottawa and Chicago) and Games (Zelda,
 * Mario, Donkey Kong, more Nintendo, Sly Cooper, Tony Hawk's Underground,
 * Consoles), Apocalypse (Nuclear, Undead, Wasteland, Cosmic, Collapse), Space
 * (Nebulae, Stars, Planets, Deep sky, Aurora), Halloween (Vampire, Haunted,
 * Witching, Graveyard, Harvest). Each
 * look comes once, as a family with a light, a mid and a dark page
 * (`FAMILY_SETS`, `familyLook`): the tones it was written in, and the rest
 * made from its own colours by `atTone`. Every one passes
 * the readability checks (text
 * 4.5:1, accent and highlight 3:1 and support 4.5:1 on the background, button
 * text 4.5:1) and keeps its colours clearly apart. The app's own default is
 * added at the front unless it is already one of them.
 *
 * A template sets two to four colours: accent and background always; leave
 * out highlight (`null`) or support and the engine infers them. Team, country
 * and province themes are made from real colours with
 * scripts/template-from-colours.mjs.
 *
 * A template can also carry a `style` — a font, backdrop and motif that go
 * with it (a console's menu) — which the Looks tab applies with the colours.
 *
 * Part of jimbo-ui (foundation — don't edit here; change jimbo-ui and update).
 */

import { BRAND } from "./brand.config";
import { atTone, fullTheme, PAGE_TONES, templateIssues, THEME_KEYS, toneOf, type PageTone, type Theme } from "./theme";

/** The type, backdrop and motif a look comes with (optional; most looks are colours only). */
export type TemplateStyle = Pick<Theme, "fonts" | "backdrop" | "motif">;
/** `kit`: a sports theme's Home (team colour), Away (white; baseball road grey) or Retro look. `style`: its own type, backdrop and motif. */
export type Template = { name: string; vibe: string; theme: Theme; kit?: "home" | "away" | "retro"; style?: TemplateStyle };
export type TemplateGroup = { label: string; templates: Template[] };
/** A category. `tabs`: show its groups as sub-tabs (one at a time) instead of stacked. */
export type TemplateSet = { label: string; groups: TemplateGroup[]; tabs?: boolean };

/** name, vibe, then accent, highlight (null = inferred), background, support (optional or null = inferred), and options. */
const t = (name: string, vibe: string, accent: string, highlight: string | null, background: string, support?: string | null,
  opts: { kit?: Template["kit"]; infer?: Theme["infer"]; style?: TemplateStyle } = {}): Template =>
  ({ name, vibe, kit: opts.kit, ...(opts.style ? { style: opts.style } : {}), theme: { accent, background, ...(highlight ? { highlight } : {}), ...(support ? { support } : {}), ...(opts.infer ? { infer: opts.infer } : {}) } });

/** Transit signage: one sans for everything, a plain page, square marks (the Berlin look, dark and light). */
const BERLIN: TemplateStyle = {
  fonts: { headings: "fira-sans", body: "fira-sans", headingsWeight: 700, bodyWeight: 400, headingsTracking: -0.01, bodyTracking: 0 },
  backdrop: { pattern: "none", base: "solid" },
  motif: "squares",
};

/** Each console look's menu feel: a heading font, a backdrop and a motif (kept generic: options anyone can pick). */
const CONSOLE: Record<string, TemplateStyle> = {
  ps1:       { fonts: { headings: "space-grotesk", headingsWeight: 700 }, backdrop: { pattern: "grid", base: "gradient" }, motif: "dots" },
  n64:       { fonts: { headings: "archivo", headingsWeight: 900 }, backdrop: { pattern: "geometry", base: "glow", motion: "pulse" }, motif: "triangles" },
  dreamcast: { fonts: { headings: "geist", headingsWeight: 700 }, backdrop: { pattern: "swirl", base: "glow", motion: "alive" }, motif: "dots" },
  ps2:       { fonts: { headings: "manrope", headingsWeight: 500, headingsTracking: 0.02 }, backdrop: { pattern: "speckle", base: "glow", motion: "alive", intensity: 0.65 }, motif: "squares" },
  xbox:      { fonts: { headings: "unbounded", headingsWeight: 700 }, backdrop: { pattern: "blobs", base: "glow", motion: "breathe" }, motif: "dots" },
  gamecube:  { fonts: { headings: "figtree", headingsWeight: 800 }, backdrop: { pattern: "cubes", base: "glow", motion: "drift" }, motif: "squares" },
  gba:       { fonts: { headings: "space-mono", headingsWeight: 700 }, backdrop: { pattern: "checks", base: "solid" }, motif: "squares" },
  psp:       { fonts: { headings: "dm-sans", headingsWeight: 500 }, backdrop: { pattern: "waves", base: "gradient", motion: "alive" }, motif: "dots" },
  x360:      { fonts: { headings: "plus-jakarta", headingsWeight: 700 }, backdrop: { pattern: "panels", base: "glow", motion: "alive" }, motif: "dots" },
  wii:       { fonts: { headings: "avenir", headingsWeight: 700 }, backdrop: { pattern: "dots", base: "solid" }, motif: "squares" },
  ps3:       { fonts: { headings: "manrope", headingsWeight: 400, headingsTracking: 0.01 }, backdrop: { pattern: "flow", base: "gradient", motion: "alive" }, motif: "dots" },
};

/** Each apocalypse look's mood: a heading font, a Ruin backdrop and a motif. */
const END: Record<string, TemplateStyle> = {
  shelter:  { fonts: { headings: "typewriter" }, backdrop: { pattern: "hazard", base: "solid" }, motif: "hazards" },
  halflife: { fonts: { headings: "space-mono", headingsWeight: 700 }, backdrop: { pattern: "fallout", base: "glow", motion: "pulse" }, motif: "trefoils" },
  winter:   { fonts: { headings: "inconsolata", headingsWeight: 700 }, backdrop: { pattern: "ash", base: "gradient", motion: "alive" }, motif: "trefoils" },
  outbreak: { fonts: { headings: "bebas" }, backdrop: { pattern: "barbed", base: "glow", motion: "alive" }, motif: "skulls" },
  night:    { fonts: { headings: "gothic", headingsWeight: 700 }, backdrop: { pattern: "smog", base: "glow", motion: "alive" }, motif: "skulls" },
  quarantine: { fonts: { headings: "dm-mono", headingsWeight: 500 }, backdrop: { pattern: "hazard", base: "solid" }, motif: "hazards" },
  dust:     { fonts: { headings: "typewriter" }, backdrop: { pattern: "cracks", base: "gradient" }, motif: "triangles" },
  scorched: { fonts: { headings: "bebas" }, backdrop: { pattern: "embers", base: "glow", motion: "alive" }, motif: "flames" },
  rust:     { fonts: { headings: "archivo", headingsWeight: 900 }, backdrop: { pattern: "skyline", base: "glow" }, motif: "squares" },
  lastlight:{ fonts: { headings: "syne", headingsWeight: 700 }, backdrop: { pattern: "shockwave", base: "glow", motion: "pulse" }, motif: "dots" },
  impact:   { fonts: { headings: "unbounded", headingsWeight: 700 }, backdrop: { pattern: "shockwave", base: "glow", motion: "alive" }, motif: "stars" },
  judgement:{ fonts: { headings: "old-print" }, backdrop: { pattern: "sunburst", base: "gradient" }, motif: "crosses" },
  drowned:  { fonts: { headings: "dm-sans", headingsWeight: 600 }, backdrop: { pattern: "waves", base: "gradient", motion: "alive" }, motif: "dots" },
  wildfire: { fonts: { headings: "archivo", headingsWeight: 800 }, backdrop: { pattern: "smog", base: "glow", motion: "alive" }, motif: "flames" },
  signal:   { fonts: { headings: "space-mono", headingsWeight: 700 }, backdrop: { pattern: "static", base: "solid", motion: "alive" }, motif: "squares" },
};

/** Each space look's feel: a heading font, a Cosmos backdrop that moves on its own, and a motif. */
const SPACE: Record<string, TemplateStyle> = {
  nursery:   { fonts: { headings: "syne", headingsWeight: 700 }, backdrop: { pattern: "nebula", base: "glow", motion: "alive" }, motif: "sparkles" },
  pillars:   { fonts: { headings: "instrument-serif", headingsWeight: 400 }, backdrop: { pattern: "nebula", base: "gradient", motion: "alive" }, motif: "stars" },
  veil:      { fonts: { headings: "manrope", headingsWeight: 300, headingsTracking: 0.04 }, backdrop: { pattern: "milkyway", base: "glow", motion: "alive" }, motif: "sparkles" },
  giant:     { fonts: { headings: "unbounded", headingsWeight: 700 }, backdrop: { pattern: "eclipse", base: "glow", motion: "alive" }, motif: "suns" },
  blue:      { fonts: { headings: "geist", headingsWeight: 300, headingsTracking: 0.03 }, backdrop: { pattern: "starfield", base: "glow", motion: "alive" }, motif: "stars" },
  dwarf:     { fonts: { headings: "space-grotesk", headingsWeight: 500 }, backdrop: { pattern: "constellations", base: "solid", motion: "alive" }, motif: "sparkles" },
  gasgiant:  { fonts: { headings: "archivo", headingsWeight: 800 }, backdrop: { pattern: "planetrise", base: "gradient", motion: "alive" }, motif: "planets" },
  ringed:    { fonts: { headings: "syne", headingsWeight: 600 }, backdrop: { pattern: "orbits", base: "glow", motion: "alive" }, motif: "planets" },
  ice:       { fonts: { headings: "dm-sans", headingsWeight: 500 }, backdrop: { pattern: "planetrise", base: "glow", motion: "alive" }, motif: "dots" },
  paleblue:  { fonts: { headings: "newsreader", headingsWeight: 500 }, backdrop: { pattern: "orbits", base: "solid", motion: "alive" }, motif: "dots" },
  horizon:   { fonts: { headings: "unbounded", headingsWeight: 500 }, backdrop: { pattern: "galaxy", base: "glow", motion: "alive" }, motif: "spirals" },
  core:      { fonts: { headings: "space-mono", headingsWeight: 700 }, backdrop: { pattern: "galaxy", base: "gradient", motion: "alive" }, motif: "spirals" },
  launch:    { fonts: { headings: "bebas" }, backdrop: { pattern: "comets", base: "glow", motion: "alive" }, motif: "rockets" },
  aurora:    { fonts: { headings: "manrope", headingsWeight: 300, headingsTracking: 0.03 }, backdrop: { pattern: "aurora", base: "glow", motion: "alive" }, motif: "dots" },
  wind:      { fonts: { headings: "syne", headingsWeight: 700 }, backdrop: { pattern: "comets", base: "gradient", motion: "alive" }, motif: "comets" },
  midnight:  { fonts: { headings: "eb-garamond", headingsWeight: 500 }, backdrop: { pattern: "aurora", base: "gradient", motion: "alive" }, motif: "suns" },
};

/** Each Halloween look's mood: a heading font, a Haunt backdrop and a motif. */
const HAUNT: Record<string, TemplateStyle> = {
  velvet:    { fonts: { headings: "old-english" }, backdrop: { pattern: "damask", base: "glow", motion: "alive" }, motif: "fangs" },
  bloodmoon: { fonts: { headings: "gothic", headingsWeight: 700 }, backdrop: { pattern: "moonlit", base: "glow", motion: "alive" }, motif: "bats" },
  court:     { fonts: { headings: "playfair", headingsWeight: 700 }, backdrop: { pattern: "candles", base: "glow", motion: "alive" }, motif: "coffins" },
  crypt:     { fonts: { headings: "old-german" }, backdrop: { pattern: "drips", base: "solid", motion: "alive" }, motif: "drops" },
  daybreak:  { fonts: { headings: "dm-serif" }, backdrop: { pattern: "arches", base: "gradient", motion: "alive" }, motif: "fangs" },
  manor:     { fonts: { headings: "pirate" }, backdrop: { pattern: "webs", base: "glow", motion: "alive" }, motif: "ghosts" },
  seance:    { fonts: { headings: "old-print" }, backdrop: { pattern: "candles", base: "gradient", motion: "alive" }, motif: "moons" },
  ecto:      { fonts: { headings: "unbounded", headingsWeight: 600 }, backdrop: { pattern: "mist", base: "glow", motion: "alive" }, motif: "ghosts" },
  witching:  { fonts: { headings: "gothic", headingsWeight: 600 }, backdrop: { pattern: "moonlit", base: "gradient", motion: "alive" }, motif: "moons" },
  cauldron:  { fonts: { headings: "pirate" }, backdrop: { pattern: "mist", base: "gradient", motion: "alive" }, motif: "spiders" },
  hex:       { fonts: { headings: "old-print" }, backdrop: { pattern: "briars", base: "solid", motion: "alive" }, motif: "stars" },
  graveyard: { fonts: { headings: "typewriter" }, backdrop: { pattern: "graveyard", base: "glow", motion: "alive" }, motif: "crosses" },
  moonmist:  { fonts: { headings: "eb-garamond", headingsWeight: 600 }, backdrop: { pattern: "graveyard", base: "gradient", motion: "alive" }, motif: "moons" },
  lantern:   { fonts: { headings: "bebas" }, backdrop: { pattern: "bats", base: "glow", motion: "alive" }, motif: "pumpkins" },
  candycorn: { fonts: { headings: "figtree", headingsWeight: 800 }, backdrop: { pattern: "bats", base: "solid", motion: "alive" }, motif: "pumpkins" },
  harvest:   { fonts: { headings: "lora", headingsWeight: 700 }, backdrop: { pattern: "briars", base: "glow", motion: "alive" }, motif: "pumpkins" },
};

// Sports: team colours, not team artwork — each theme uses only a team's own colours
// and lighter or darker versions of them. Every team has a Home look (its colour) and
// an Away look (white; road grey for baseball); some Toronto and Ottawa teams a Retro one.
// Vibes start with the team's city ("Toronto · …"), which builds the city tabs.
const NHL: Template[] = [
  t("Ducks", "Anaheim · orange, gold, black", "#F58A50", "#B9975B", "#000000", "#C8AE7F", { kit: "home" }),
  t("Ducks", "Anaheim · away · orange, gold, black", "#C54C0B", "#000000", "#FCF9F6", "#9F3D09", { kit: "away" }),
  t("Bruins", "Boston · gold and black", "#FFB81C", "#FFD578", "#000000", "#FFC84F", { kit: "home" }),
  t("Bruins", "Boston · away · gold and black", "#000000", "#966700", "#FCFAF5", "#2E2E2E", { kit: "away" }),
  t("Sabres", "Buffalo · navy and gold", "#FFB81C", "#FFFFFF", "#003087", "#FFC84F", { kit: "home" }),
  t("Sabres", "Buffalo · away · navy and gold", "#003087", "#0042BA", "#F6F7F8", "#001E54", { kit: "away" }),
  t("Flames", "Calgary · red, yellow, black", "#C8102E", "#F1BE48", "#111111", "#F5CF77", { kit: "home" }),
  t("Flames", "Calgary · away · red, yellow, black", "#C8102E", "#990C23", "#FBF6F6", "#73091A", { kit: "away" }),
  t("Hurricanes", "Carolina · red, black, silver", "#CE1126", "#A4A9AD", "#000000", "#FFFFFF", { kit: "home" }),
  t("Hurricanes", "Carolina · away · red, black, silver", "#CE1126", "#000000", "#FBF6F6", "#9F0D1D", { kit: "away" }),
  t("Blackhawks", "Chicago · red, black, orange, green", "#CF0A2C", "#FF671B", "#000000", "#FF894E", { kit: "home" }),
  t("Blackhawks", "Chicago · away · red, black, orange, green", "#CF0A2C", "#000000", "#FBF6F6", "#9E0822", { kit: "away" }),
  t("Avalanche", "Colorado · burgundy, blue, silver", "#236192", "#A2AAAD", "#040304", "#4091D1", { kit: "home" }),
  t("Avalanche", "Colorado · away · burgundy, blue, silver", "#6F263D", "#236192", "#F8F7F6", "#491928", { kit: "away" }),
  t("Blue Jackets", "Columbus · navy and red", "#E6132A", "#FFFFFF", "#002654", "#D9DEE5", { kit: "home" }),
  t("Blue Jackets", "Columbus · away · navy and red", "#002654", "#CE1126", "#F6F7F7", "#003D87", { kit: "away" }),
  t("Stars", "Dallas · victory green, silver, black", "#00C486", "#00EDA2", "#005439", "#FFFFFF", { kit: "home" }),
  t("Stars", "Dallas · away · victory green, silver, black", "#006847", "#111111", "#F6F8F7", "#004F36", { kit: "away" }),
  t("Red Wings", "Detroit · red and white", "#CE1126", "#FFFFFF", "#1A0C10", "#D6D6D6", { kit: "home" }),
  t("Red Wings", "Detroit · away · red and white", "#CE1126", "#9F0D1D", "#FBF6F6", "#790A16", { kit: "away" }),
  t("Oilers", "Edmonton · navy and orange", "#FFFFFF", "#FF4C00", "#041E42", "#FF7033", { kit: "home" }),
  t("Oilers", "Edmonton · away · navy and orange", "#041E42", "#073472", "#F6F6F6", "#010812", { kit: "away" }),
  t("Panthers", "Florida · red, navy, gold", "#C8102E", "#B9975B", "#03132A", "#FFFFFF", { kit: "home" }),
  t("Panthers", "Florida · away · red, navy, gold", "#C8102E", "#041E42", "#FBF6F6", "#990C23", { kit: "away" }),
  t("Kings", "Los Angeles · black, silver, white", "#A2AAAD", "#FFFFFF", "#111111", "#D3D7D8", { kit: "home" }),
  t("Kings", "Los Angeles · away · black, silver, white", "#111111", "#3F3F3F", "#F6F6F5", null, { kit: "away", infer: "tonal" }),
  t("Wild", "Minnesota · forest green, red, gold", "#EAAA00", "#33AD7F", "#154734", "#DDCBA4", { kit: "home" }),
  t("Wild", "Minnesota · away · forest green, red, gold", "#154734", "#A6192E", "#F6F7F6", "#216E51", { kit: "away" }),
  t("Canadiens", "Montréal · red, blue, white", "#C52233", "#FFFFFF", "#010206", "#D6D6D6", { kit: "home" }),
  t("Canadiens", "Montréal · away · red, blue, white", "#AF1E2D", "#192168", "#FAF6F6", "#831722", { kit: "away" }),
  t("Predators", "Nashville · gold and navy", "#FFB81C", "#FFD578", "#041E42", "#FFC84F", { kit: "home" }),
  t("Predators", "Nashville · away · gold and navy", "#041E42", "#073472", "#FCFAF5", "#010812", { kit: "away" }),
  t("Devils", "New Jersey · red and black", "#CE1126", "#FFFFFF", "#000000", "#D6D6D6", { kit: "home" }),
  t("Devils", "New Jersey · away · red and black", "#CE1126", "#000000", "#FBF6F6", "#9F0D1D", { kit: "away" }),
  t("Islanders", "New York · blue and orange", "#F58C48", "#FFFFFF", "#004887", "#D9E5F0", { kit: "home" }),
  t("Islanders", "New York · away · blue and orange", "#00539B", "#003868", "#F6F8F9", "#00223F", { kit: "away" }),
  t("Rangers", "New York · blue and red", "#FFFFFF", "#B3C3E5", "#0038A8", "#D9E1F2", { kit: "home" }),
  t("Rangers", "New York · away · blue and red", "#0038A8", "#CE1126", "#F6F7F9", "#002775", { kit: "away" }),
  t("Senators", "Ottawa · red, black, gold", "#C52032", "#C2912C", "#000000", "#FFFFFF", { kit: "home" }),
  t("Senators", "Ottawa · away · red, black, gold", "#C52032", "#000000", "#FBF7F6", "#991927", { kit: "away" }),
  t("Flyers", "Philadelphia · orange and black", "#FFFFFF", "#F74902", "#000000", "#FD6B2F", { kit: "home" }),
  t("Flyers", "Philadelphia · away · orange and black", "#000000", "#F74902", "#FCF8F5", "#9C2E01", { kit: "away" }),
  t("Penguins", "Pittsburgh · black and gold", "#FCB514", "#FFFFFF", "#000000", "#FDC546", { kit: "home" }),
  t("Penguins", "Pittsburgh · away · black and gold", "#000000", "#2E2E2E", "#FCFAF5", "#614401", { kit: "away" }),
  t("Sharks", "San Jose · teal, orange, black", "#FF7F04", "#00C3D1", "#005056", "#00E9FA", { kit: "home" }),
  t("Sharks", "San Jose · away · teal, orange, black", "#006D75", "#003D42", "#F6F8F8", "#001719", { kit: "away" }),
  t("Kraken", "Seattle · deep sea, ice blue, red", "#99D9D9", "#E9072B", "#001628", "#DCF2F2", { kit: "home" }),
  t("Kraken", "Seattle · away · deep sea, ice blue, red", "#001628", "#00325B", "#FAFBFA", "#00080F", { kit: "away" }),
  t("Blues", "St. Louis · blue, gold, navy", "#FCB514", "#FDD26F", "#002F87", "#FDC546", { kit: "home" }),
  t("Blues", "St. Louis · away · blue, gold, navy", "#002F87", "#0041BA", "#F6F7F8", "#001D54", { kit: "away" }),
  t("Lightning", "Tampa Bay · blue and white", "#FFFFFF", "#B3BFD2", "#002868", "#D9DFE8", { kit: "home" }),
  t("Lightning", "Tampa Bay · away · blue and white", "#002868", "#003C9B", "#F6F7F7", "#001435", { kit: "away" }),
  t("Maple Leafs", "Toronto · blue and white", "#FFFFFF", "#B3BCCE", "#00205B", "#D9DEE6", { kit: "home" }),
  t("Maple Leafs", "Toronto · away · blue and white", "#00205B", "#00328E", "#F6F7F7", "#001742", { kit: "away" }),
  t("Mammoth", "Utah · mountain blue and black", "#6CACE4", "#BAD8F2", "#010101", "#97C4EC", { kit: "home" }),
  t("Mammoth", "Utah · away · mountain blue and black", "#010101", "#2680CE", "#F8FAFA", "#2F2F2F", { kit: "away" }),
  t("Canucks", "Vancouver · blue, green, navy", "#00843D", "#00B755", "#00205B", "#00E067", { kit: "home" }),
  t("Canucks", "Vancouver · away · blue, green, navy", "#00205B", "#00843D", "#F6F7F7", "#002975", { kit: "away" }),
  t("Golden Knights", "Vegas · gold, steel, red", "#BCA26C", "#C8102E", "#000000", "#D1BF99", { kit: "home" }),
  t("Golden Knights", "Vegas · away · gold, steel, red", "#333F42", "#977C44", "#FAF9F7", "#C8102E", { kit: "away" }),
  t("Capitals", "Washington · red and navy", "#C8102E", "#FFFFFF", "#03132A", "#D6D6D6", { kit: "home" }),
  t("Capitals", "Washington · away · red and navy", "#C8102E", "#041E42", "#FBF6F6", "#990C23", { kit: "away" }),
  t("Jets", "Winnipeg · navy, blue, red", "#FFFFFF", "#007AF3", "#041E42", "#D9DDE3", { kit: "home" }),
  t("Jets", "Winnipeg · away · navy, blue, red", "#041E42", "#004C97", "#F6F6F6", "#073472", { kit: "away" }),
  t("Original Senators", "Ottawa · NHL retro · 1903–34 barber pole, red, black, white", "#C8102E", "#000000", "#FBF6F6", "#990C23", { kit: "retro" }),
  t("Senators ’92", "Ottawa · NHL retro · 1992–2007, black, red, gold", "#DA1A32", "#B79257", "#000000", "#FFFFFF", { kit: "retro" }),
  t("St. Pats", "Toronto · NHL retro · Maple Leafs 1919–27, green and white", "#FFFFFF", "#00B381", "#00523B", "#D6D6D6", { kit: "retro" }),
];
const NBA: Template[] = [
  t("Hawks", "Atlanta · red, volt, charcoal", "#C1D32F", "#E03A3E", "#26282A", "#CEDC59", { kit: "home" }),
  t("Hawks", "Atlanta · away · red, volt, charcoal", "#DD2428", "#E35054", "#FBF7F6", "#A41A1D", { kit: "away" }),
  t("Celtics", "Boston · green and gold", "#C1A165", "#00D659", "#005122", "#FFFFFF", { kit: "home" }),
  t("Celtics", "Boston · away · green and gold", "#007A33", "#00471E", "#F6F9F6", "#006128", { kit: "away" }),
  t("Nets", "Brooklyn · black and white", "#FFFFFF", "#707372", "#000000", "#D9D9D9", { kit: "home" }),
  t("Nets", "Brooklyn · away · black and white", "#000000", "#2E2E2E", "#F6F6F5", "#575958", { kit: "away" }),
  t("Hornets", "Charlotte · purple and teal", "#00788C", "#A1A1A4", "#1D1160", "#00C7E8", { kit: "home" }),
  t("Hornets", "Charlotte · away · purple and teal", "#1D1160", "#00788C", "#F6F6F7", "#160D4A", { kit: "away" }),
  t("Bulls", "Chicago · red and black", "#CE1141", "#FFFFFF", "#000000", "#D6D6D6", { kit: "home" }),
  t("Bulls", "Chicago · away · red and black", "#CE1141", "#000000", "#FBF6F6", "#9F0D32", { kit: "away" }),
  t("Cavaliers", "Cleveland · wine, gold, navy", "#FDBB30", "#FDCC63", "#000307", "#FED98B", { kit: "home" }),
  t("Cavaliers", "Cleveland · away · wine, gold, navy", "#860038", "#530023", "#F9F6F6", "#B9004D", { kit: "away" }),
  t("Mavericks", "Dallas · blue, navy, silver", "#B8C4CA", "#FFFFFF", "#004A7D", "#D9E5EE", { kit: "home" }),
  t("Mavericks", "Dallas · away · blue, navy, silver", "#00538C", "#002B5E", "#F6F8F8", "#003559", { kit: "away" }),
  t("Nuggets", "Denver · gold, navy, red", "#FEC524", "#FED257", "#0E2240", "#FEDD7F", { kit: "home" }),
  t("Nuggets", "Denver · away · gold, navy, red", "#0E2240", "#8B2131", "#FCFBF6", "#17386A", { kit: "away" }),
  t("Pistons", "Detroit · red and blue", "#C8102E", "#FFFFFF", "#07102D", "#738EE9", { kit: "home" }),
  t("Pistons", "Detroit · away · red and blue", "#C8102E", "#1D42BA", "#FBF6F6", "#990C23", { kit: "away" }),
  t("Warriors", "Golden State · blue and gold", "#FFC72C", "#FFFFFF", "#1D428A", "#FFD55F", { kit: "home" }),
  t("Warriors", "Golden State · away · blue and gold", "#1D428A", "#142E60", "#F6F7F8", "#2656B4", { kit: "away" }),
  t("Rockets", "Houston · red and black", "#CE1141", "#C4CED4", "#000000", "#FFFFFF", { kit: "home" }),
  t("Rockets", "Houston · away · red and black", "#CE1141", "#000000", "#FBF6F6", "#9F0D32", { kit: "away" }),
  t("Pacers", "Indiana · navy and gold", "#FDBB30", "#FFFFFF", "#002D62", "#FDCC63", { kit: "home" }),
  t("Pacers", "Indiana · away · navy and gold", "#002D62", "#004495", "#F6F7F7", "#00162F", { kit: "away" }),
  t("Clippers", "LA · red, blue, black", "#C8102E", "#2F67D3", "#081225", "#FFFFFF", { kit: "home" }),
  t("Clippers", "LA · away · red, blue, black", "#C8102E", "#1D428A", "#FBF6F6", "#990C23", { kit: "away" }),
  t("Lakers", "Los Angeles · purple and gold", "#FDB927", "#FFFFFF", "#552583", "#FDC95A", { kit: "home" }),
  t("Lakers", "Los Angeles · away · purple and gold", "#552583", "#6F30AB", "#F8F7F8", "#3B1A5B", { kit: "away" }),
  t("Grizzlies", "Memphis · beale blue, navy, gold", "#99A9C9", "#F5B112", "#374869", "#FFFFFF", { kit: "home" }),
  t("Grizzlies", "Memphis · away · beale blue, navy, gold", "#526A9A", "#12173F", "#F8F9F9", "#3B4C6F", { kit: "away" }),
  t("Heat", "Miami · red, yellow, black", "#F9A01B", "#CB003D", "#040404", "#FAB54D", { kit: "home" }),
  t("Heat", "Miami · away · red, yellow, black", "#98002E", "#65001F", "#FAF6F6", "#3C0012", { kit: "away" }),
  t("Bucks", "Milwaukee · green, cream, blue", "#EEE1C6", "#00CC4D", "#00471B", "#FAF6ED", { kit: "home" }),
  t("Bucks", "Milwaukee · away · green, cream, blue", "#00471B", "#007A2E", "#F6F7F5", "#006125", { kit: "away" }),
  t("Timberwolves", "Minnesota · navy, blue, green", "#78BE20", "#2D7CBB", "#0C2340", "#FFFFFF", { kit: "home" }),
  t("Timberwolves", "Minnesota · away · navy, blue, green", "#0C2340", "#236192", "#F6F7F6", "#143A6B", { kit: "away" }),
  t("Pelicans", "New Orleans · navy, red, gold", "#E01233", "#85714D", "#0C2340", "#FFFFFF", { kit: "home" }),
  t("Pelicans", "New Orleans · away · navy, red, gold", "#0C2340", "#C8102E", "#F6F7F6", "#143A6B", { kit: "away" }),
  t("Knicks", "New York · blue and orange", "#F58426", "#FFFFFF", "#004A7E", "#D9E9F4", { kit: "home" }),
  t("Knicks", "New York · away · blue and orange", "#006BB6", "#004D83", "#F6F8F9", "#00355A", { kit: "away" }),
  t("Thunder", "Oklahoma City · blue, orange, yellow", "#1EACFF", "#FDBB30", "#004A74", "#FFFFFF", { kit: "home" }),
  t("Thunder", "Oklahoma City · away · blue, orange, yellow", "#007AC1", "#EF3B24", "#F6F9FA", "#005A8E", { kit: "away" }),
  t("Magic", "Orlando · blue, silver, black", "#1DA9FF", "#C4CED4", "#004B79", "#FFFFFF", { kit: "home" }),
  t("Magic", "Orlando · away · blue, silver, black", "#0077C0", "#000000", "#F6F9FA", "#00578D", { kit: "away" }),
  t("76ers", "Philadelphia · blue, red, navy", "#3CAEFF", "#FFFFFF", "#004A7E", "#D9E9F4", { kit: "home" }),
  t("76ers", "Philadelphia · away · blue, red, navy", "#006BB6", "#ED174C", "#F6F8F9", "#004D83", { kit: "away" }),
  t("Suns", "Phoenix · purple, orange, gold", "#F9AD1B", "#E56020", "#1D1160", "#EA814E", { kit: "home" }),
  t("Suns", "Phoenix · away · purple, orange, gold", "#1D1160", "#2A198B", "#F6F6F7", "#160D4A", { kit: "away" }),
  t("Trail Blazers", "Portland · red and black", "#FFFFFF", "#E03A3E", "#000000", "#E76669", { kit: "home" }),
  t("Trail Blazers", "Portland · away · red and black", "#DD2428", "#E35054", "#FBF7F6", "#000000", { kit: "away" }),
  t("Kings", "Sacramento · purple and grey", "#FFFFFF", "#92A0A7", "#5A2D81", "#E6E0EC", { kit: "home" }),
  t("Kings", "Sacramento · away · purple and grey", "#5A2D81", "#63727A", "#F8F7F8", "#40205B", { kit: "away" }),
  t("Spurs", "San Antonio · silver and black, fiesta accents", "#C4CED4", "#FFFFFF", "#000000", "#00B2A9", { kit: "home" }),
  t("Spurs", "San Antonio · away · silver and black, fiesta accents", "#000000", "#2E2E2E", "#F6FAF9", "#005652", { kit: "away" }),
  t("Raptors", "Toronto · red, black, gold", "#CE1141", "#B4975A", "#000000", "#FFFFFF", { kit: "home" }),
  t("Raptors", "Toronto · away · red, black, gold", "#CE1141", "#000000", "#FBF6F6", "#9F0D32", { kit: "away" }),
  t("Jazz", "Utah · purple and black", "#FFFFFF", "#C9C0DA", "#4B2C83", "#E4DFEC", { kit: "home" }),
  t("Jazz", "Utah · away · purple and black", "#4B2C83", "#000000", "#F8F7F8", "#6139A9", { kit: "away" }),
  t("Wizards", "Washington · navy, red, silver", "#C4CED4", "#EB435D", "#002B5C", "#FFFFFF", { kit: "home" }),
  t("Wizards", "Washington · away · navy, red, silver", "#002B5C", "#E31837", "#F6F7F7", "#00438F", { kit: "away" }),
  t("Raptors ’95", "Toronto · NBA retro · purple, red, black, silver", "#BB9CE0", "#A1A1A4", "#5D2F96", "#FFFFFF", { kit: "retro" }),
];
const MLB: Template[] = [
  t("Diamondbacks", "Arizona · sedona red, sand, teal", "#BD1C36", "#E3D4AD", "#040404", "#30CED8", { kit: "home" }),
  t("Diamondbacks", "Arizona · away · sedona red, sand, teal", "#A71930", "#7B1223", "#DCDFE2", "#570D19", { kit: "away" }),
  t("Braves", "Atlanta · red, navy, gold", "#CE1141", "#EAAA00", "#0B172E", "#FFFFFF", { kit: "home" }),
  t("Braves", "Atlanta · away · red, navy, gold", "#CE1141", "#13274F", "#DCDFE2", "#9F0D32", { kit: "away" }),
  t("Orioles", "Baltimore · orange and black", "#FFFFFF", "#DF4601", "#000000", "#D6D6D6", { kit: "home" }),
  t("Orioles", "Baltimore · away · orange and black", "#C63E01", "#000000", "#DCDFE2", "#842901", { kit: "away" }),
  t("Red Sox", "Boston · red and navy", "#BD3039", "#FFFFFF", "#071526", "#D6D6D6", { kit: "home" }),
  t("Red Sox", "Boston · away · red and navy", "#BD3039", "#0C2340", "#DCDFE2", "#94262D", { kit: "away" }),
  t("Cubs", "Chicago · blue and red", "#FFFFFF", "#B7C2DB", "#0E3386", "#DBE0ED", { kit: "home" }),
  t("Cubs", "Chicago · away · blue and red", "#0E3386", "#CC3433", "#DCDFE2", "#1345B4", { kit: "away" }),
  t("White Sox", "Chicago · black, silver, white", "#C4CED4", "#FFFFFF", "#27251F", "#9E9D9A", { kit: "home" }),
  t("White Sox", "Chicago · away · black, silver, white", "#27251F", "#5A5648", "#DCDFE2", "#0B0A08", { kit: "away" }),
  t("Reds", "Cincinnati · red and black", "#C6011F", "#F90127", "#000000", "#FFFFFF", { kit: "home" }),
  t("Reds", "Cincinnati · away · red and black", "#C6011F", "#000000", "#DCDFE2", "#930117", { kit: "away" }),
  t("Guardians", "Cleveland · navy and red", "#FFFFFF", "#B3C3CE", "#00385D", "#D9E1E7", { kit: "home" }),
  t("Guardians", "Cleveland · away · navy and red", "#00385D", "#E50022", "#DCDFE2", "#005790", { kit: "away" }),
  t("Rockies", "Colorado · purple, silver, black", "#C4CED4", "#FFFFFF", "#333366", null, { kit: "home", infer: "tonal" }),
  t("Rockies", "Colorado · away · purple, silver, black", "#333366", "#131413", "#DCDFE2", "#444488", { kit: "away" }),
  t("Tigers", "Detroit · navy and orange", "#FFFFFF", "#FA4616", "#0C2340", "#FB6E48", { kit: "home" }),
  t("Tigers", "Detroit · away · navy and orange", "#0C2340", "#143A6B", "#DCDFE2", "#040C15", { kit: "away" }),
  t("Astros", "Houston · navy and orange", "#F4911E", "#EB6E1F", "#002D62", "#FFFFFF", { kit: "home" }),
  t("Astros", "Houston · away · navy and orange", "#002D62", "#004495", "#DCDFE2", "#00162F", { kit: "away" }),
  t("Royals", "Kansas City · royal blue and gold", "#BD9B60", "#FFFFFF", "#004687", "#D8C4A1", { kit: "home" }),
  t("Royals", "Kansas City · away · royal blue and gold", "#004687", "#002C54", "#DCDFE2", "#00162B", { kit: "away" }),
  t("Angels", "Los Angeles · red, navy, silver", "#D30026", "#0060BF", "#000408", "#FFFFFF", { kit: "home" }),
  t("Angels", "Los Angeles · away · red, navy, silver", "#BA0021", "#003263", "#DCDFE2", "#870018", { kit: "away" }),
  t("Dodgers", "Los Angeles · blue and red", "#FFFFFF", "#B3CEE1", "#004B83", "#D9E6F0", { kit: "home" }),
  t("Dodgers", "Los Angeles · away · blue and red", "#005A9C", "#003D69", "#DCDFE2", "#002540", { kit: "away" }),
  t("Marlins", "Miami · blue, red, slate", "#00B6FA", "#EF3340", "#000000", "#3DCAFF", { kit: "home" }),
  t("Marlins", "Miami · away · blue, red, slate", "#006084", "#DE1120", "#DCDFE2", "#00435B", { kit: "away" }),
  t("Brewers", "Milwaukee · navy and gold", "#FFC52F", "#FFFFFF", "#12284B", "#FFD362", { kit: "home" }),
  t("Brewers", "Milwaukee · away · navy and gold", "#12284B", "#081222", "#DCDFE2", "#1C3E74", { kit: "away" }),
  t("Twins", "Minnesota · navy, red, gold", "#C1A26D", "#EE295E", "#002B5C", "#FFFFFF", { kit: "home" }),
  t("Twins", "Minnesota · away · navy, red, gold", "#002B5C", "#D31145", "#DCDFE2", "#00438F", { kit: "away" }),
  t("Mets", "New York · blue and orange", "#FFFFFF", "#FF5910", "#002D72", "#D9E0EA", { kit: "home" }),
  t("Mets", "New York · away · blue and orange", "#002D72", "#0041A5", "#DCDFE2", "#00193F", { kit: "away" }),
  t("Yankees", "New York · navy, grey, white", "#C4CED3", "#FFFFFF", "#003087", "#B3C1DB", { kit: "home" }),
  t("Yankees", "New York · away · navy, grey, white", "#003087", "#0042BA", "#DCDFE2", "#001E54", { kit: "away" }),
  t("Athletics", "Sacramento · green and gold", "#EFB21E", "#009481", "#003831", "#FFFFFF", { kit: "home" }),
  t("Athletics", "Sacramento · away · green and gold", "#003831", "#006B5E", "#DCDFE2", "#001E1B", { kit: "away" }),
  t("Phillies", "Philadelphia · red and blue", "#FFFFFF", "#EA2F3E", "#00255E", "#D6D6D6", { kit: "home" }),
  t("Phillies", "Philadelphia · away · red and blue", "#D21523", "#002D72", "#DCDFE2", "#950F19", { kit: "away" }),
  t("Pirates", "Pittsburgh · black and gold", "#FDB827", "#FFFFFF", "#27251F", "#FDC95A", { kit: "home" }),
  t("Pirates", "Pittsburgh · away · black and gold", "#27251F", "#5A5648", "#DCDFE2", "#0B0A08", { kit: "away" }),
  t("Padres", "San Diego · brown and gold", "#FFC425", "#FFFFFF", "#2F241D", "#FFD258", { kit: "home" }),
  t("Padres", "San Diego · away · brown and gold", "#2F241D", "#684F40", "#DCDFE2", "#0F0C0A", { kit: "away" }),
  t("Giants", "San Francisco · orange, black, cream", "#FD7F51", "#FD5A1E", "#27251F", "#EFD19F", { kit: "home" }),
  t("Giants", "San Francisco · away · orange, black, cream", "#27251F", "#BE3402", "#DCDFE2", "#434036", { kit: "away" }),
  t("Mariners", "Seattle · navy, teal, silver", "#C4CED4", "#008F8F", "#0C2C56", "#00B8B8", { kit: "home" }),
  t("Mariners", "Seattle · away · navy, teal, silver", "#0C2C56", "#005C5C", "#DCDFE2", "#124383", { kit: "away" }),
  t("Cardinals", "St. Louis · red, navy, yellow", "#C41E3A", "#FEDB00", "#061322", "#FFFFFF", { kit: "home" }),
  t("Cardinals", "St. Louis · away · red, navy, yellow", "#C41E3A", "#0C2340", "#DCDFE2", "#98172D", { kit: "away" }),
  t("Rays", "Tampa Bay · navy, columbia blue, yellow", "#8FBCE6", "#F5D130", "#092C5C", "#B9D5EF", { kit: "home" }),
  t("Rays", "Tampa Bay · away · navy, columbia blue, yellow", "#092C5C", "#0E428A", "#DCDFE2", "#04162E", { kit: "away" }),
  t("Rangers", "Texas · blue and red", "#FFFFFF", "#B3C2D7", "#003278", "#D9E0EB", { kit: "home" }),
  t("Rangers", "Texas · away · blue and red", "#003278", "#C0111F", "#DCDFE2", "#0047AB", { kit: "away" }),
  t("Blue Jays", "Toronto · blue, navy, red", "#FFFFFF", "#B8C9DD", "#12488A", "#DCE4EE", { kit: "home" }),
  t("Blue Jays", "Toronto · away · blue, navy, red", "#134A8E", "#1D2D5C", "#DCDFE2", "#08203D", { kit: "away" }),
  t("Nationals", "Washington · red and navy", "#C40003", "#FFFFFF", "#010206", "#D6D6D6", { kit: "home" }),
  t("Nationals", "Washington · away · red and navy", "#AB0003", "#14225A", "#DCDFE2", "#780002", { kit: "away" }),
  t("Blue Jays ’77", "Toronto · MLB retro · powder blue, royal blue, red", "#134A8E", "#E8291C", "#F6F8F8", "#0D3361", { kit: "retro" }),
];
const NFL: Template[] = [
  t("Cardinals", "Arizona · red, black, yellow", "#C02D50", "#FFB612", "#040404", "#FFFFFF", { kit: "home" }),
  t("Cardinals", "Arizona · away · red, black, yellow", "#97233F", "#000000", "#F9F7F6", "#6E192E", { kit: "away" }),
  t("Falcons", "Atlanta · red, black, silver", "#BD1C36", "#A5ACAF", "#040404", "#FFFFFF", { kit: "home" }),
  t("Falcons", "Atlanta · away · red, black, silver", "#A71930", "#000000", "#FAF6F6", "#7B1223", { kit: "away" }),
  t("Ravens", "Baltimore · purple, black, gold", "#FFFFFF", "#9E7C0C", "#241773", "#CDA110", { kit: "home" }),
  t("Ravens", "Baltimore · away · purple, black, gold", "#241773", "#000000", "#F7F6F8", "#311F9E", { kit: "away" }),
  t("Bills", "Buffalo · blue and red", "#FFFFFF", "#B3C2DD", "#00338D", "#D9E0EE", { kit: "home" }),
  t("Bills", "Buffalo · away · blue and red", "#00338D", "#C60C30", "#F6F7F8", "#0045C0", { kit: "away" }),
  t("Panthers", "Carolina · panther blue, black, silver", "#27B5FF", "#BFC0BF", "#004C73", "#FFFFFF", { kit: "home" }),
  t("Panthers", "Carolina · away · panther blue, black, silver", "#0074B1", "#101820", "#F6F9FA", "#00496E", { kit: "away" }),
  t("Bears", "Chicago · navy and orange", "#C83803", "#FFFFFF", "#0B162A", "#D6D6D6", { kit: "home" }),
  t("Bears", "Chicago · away · navy and orange", "#0B162A", "#C83803", "#FBF7F5", "#162B52", { kit: "away" }),
  t("Bengals", "Cincinnati · orange and black", "#FFFFFF", "#FB4F14", "#000000", "#FC7546", { kit: "home" }),
  t("Bengals", "Cincinnati · away · orange and black", "#000000", "#F14104", "#FCF8F5", "#B02F03", { kit: "away" }),
  t("Browns", "Cleveland · brown and orange", "#FFFFFF", "#FF3C00", "#311D00", "#E0DDD9", { kit: "home" }),
  t("Browns", "Cleveland · away · brown and orange", "#311D00", "#180E00", "#F7F6F5", "#4B2C00", { kit: "away" }),
  t("Cowboys", "Dallas · blue, navy, silver", "#FFFFFF", "#869397", "#003594", "#B7BFC1", { kit: "home" }),
  t("Cowboys", "Dallas · away · blue, navy, silver", "#003594", "#041E42", "#F6F7F8", "#0047C7", { kit: "away" }),
  t("Broncos", "Denver · orange and navy", "#FFFFFF", "#FB4F14", "#002244", "#FC7546", { kit: "home" }),
  t("Broncos", "Denver · away · orange and navy", "#002244", "#F14104", "#FCF8F5", "#B02F03", { kit: "away" }),
  t("Lions", "Detroit · honolulu blue and silver", "#B0B7BC", "#13ACFF", "#004B74", "#FFFFFF", { kit: "home" }),
  t("Lions", "Detroit · away · honolulu blue and silver", "#0076B6", "#005583", "#F6F9F9", "#003A5A", { kit: "away" }),
  t("Packers", "Green Bay · green and gold", "#FFB612", "#FFFFFF", "#203731", "#FFC645", { kit: "home" }),
  t("Packers", "Green Bay · away · green and gold", "#203731", "#0D1714", "#F7F7F6", "#33574E", { kit: "away" }),
  t("Texans", "Houston · deep steel blue and red", "#FFFFFF", "#0B75AC", "#03202F", "#D9DEE0", { kit: "home" }),
  t("Texans", "Houston · away · deep steel blue and red", "#03202F", "#A71930", "#F6F7F6", "#06415F", { kit: "away" }),
  t("Colts", "Indianapolis · speed blue and white", "#A2AAAD", "#FFFFFF", "#002C5F", "#D3D7D8", { kit: "home" }),
  t("Colts", "Indianapolis · away · speed blue and white", "#002C5F", "#004492", "#F6F7F7", "#00142C", { kit: "away" }),
  t("Jaguars", "Jacksonville · black, gold, teal", "#D7A22A", "#007D92", "#101820", "#DFB555", { kit: "home" }),
  t("Jaguars", "Jacksonville · away · black, gold, teal", "#101820", "#2F465D", "#FBFAF6", "#006778", { kit: "away" }),
  t("Chiefs", "Kansas City · red and gold", "#E31837", "#FFB81C", "#1B0D11", "#FFFFFF", { kit: "home" }),
  t("Chiefs", "Kansas City · away · red and gold", "#E31837", "#B5132C", "#FBF6F6", "#900F23", { kit: "away" }),
  t("Raiders", "Las Vegas · silver and black", "#A5ACAF", "#FFFFFF", "#000000", "#D6D9DA", { kit: "home" }),
  t("Raiders", "Las Vegas · away · silver and black", "#000000", "#2E2E2E", "#F6F6F5", "#4E5558", { kit: "away" }),
  t("Chargers", "Los Angeles · powder blue, gold, navy", "#FFC20E", "#00A1F9", "#004B74", "#FFCF41", { kit: "home" }),
  t("Chargers", "Los Angeles · away · powder blue, gold, navy", "#0070AD", "#00456A", "#F6F9FA", "#002A5E", { kit: "away" }),
  t("Rams", "Los Angeles · royal blue and sol", "#FFA300", "#FF8200", "#003594", "#FFB533", { kit: "home" }),
  t("Rams", "Los Angeles · away · royal blue and sol", "#003594", "#0047C7", "#F6F7F8", "#002361", { kit: "away" }),
  t("Dolphins", "Miami · aqua and orange", "#00BECA", "#1DF2FF", "#005055", "#FFFFFF", { kit: "home" }),
  t("Dolphins", "Miami · away · aqua and orange", "#00767E", "#E34402", "#F6F9F9", "#00383B", { kit: "away" }),
  t("Vikings", "Minnesota · purple and gold", "#FFC62F", "#FFFFFF", "#4F2683", "#FFD462", { kit: "home" }),
  t("Vikings", "Minnesota · away · purple and gold", "#4F2683", "#6731AB", "#F8F7F8", "#371B5B", { kit: "away" }),
  t("Patriots", "New England · navy, red, silver", "#DE0D36", "#B0B7BC", "#002244", "#FFFFFF", { kit: "home" }),
  t("Patriots", "New England · away · navy, red, silver", "#002244", "#C60C30", "#F6F7F6", "#003C77", { kit: "away" }),
  t("Saints", "New Orleans · old gold and black", "#D3BC8D", "#EDE3CF", "#101820", "#FFFFFF", { kit: "home" }),
  t("Saints", "New Orleans · away · old gold and black", "#101820", "#9E7E3D", "#FBFAF8", "#213242", { kit: "away" }),
  t("Giants", "New York · blue, red, grey", "#A5ACAF", "#FFFFFF", "#0B2265", "#D6D9DA", { kit: "home" }),
  t("Giants", "New York · away · blue, red, grey", "#0B2265", "#A71930", "#F6F7F7", "#103193", { kit: "away" }),
  t("Jets", "New York · green, white, black", "#FFFFFF", "#29C591", "#11533D", "#D6D6D6", { kit: "home" }),
  t("Jets", "New York · away · green, white, black", "#125740", "#092D21", "#F6F8F6", "#030D09", { kit: "away" }),
  t("Eagles", "Philadelphia · midnight green and silver", "#A5ACAF", "#00C4D9", "#004C54", "#D6D9DA", { kit: "home" }),
  t("Eagles", "Philadelphia · away · midnight green and silver", "#004C54", "#001E21", "#F6F8F7", "#000000", { kit: "away" }),
  t("Steelers", "Pittsburgh · gold, black, Steelmark red and blue", "#FFB612", "#FFD26E", "#101820", "#FFC645", { kit: "home" }),
  t("Steelers", "Pittsburgh · away · gold, black, Steelmark red and blue", "#101820", "#B57D00", "#FCFAF5", "#C60C30", { kit: "away" }),
  t("49ers", "San Francisco · red and gold", "#C30000", "#B3995D", "#050203", "#FFFFFF", { kit: "home" }),
  t("49ers", "San Francisco · away · red and gold", "#AA0000", "#770000", "#FAF6F5", "#4E0000", { kit: "away" }),
  t("Seahawks", "Seattle · navy, action green, grey", "#69BE28", "#A5ACAF", "#002244", "#99DE64", { kit: "home" }),
  t("Seahawks", "Seattle · away · navy, action green, grey", "#002244", "#003C77", "#F6F7F6", "#000811", { kit: "away" }),
  t("Buccaneers", "Tampa Bay · red, orange, pewter", "#D50A0A", "#FF7900", "#0A0A08", "#FF9433", { kit: "home" }),
  t("Buccaneers", "Tampa Bay · away · red, orange, pewter", "#D50A0A", "#A40808", "#FBF6F5", "#7D0606", { kit: "away" }),
  t("Titans", "Tennessee · navy, titans blue, red", "#75ACE3", "#FFFFFF", "#0C2340", "#97C0EA", { kit: "home" }),
  t("Titans", "Tennessee · away · navy, titans blue, red", "#0C2340", "#143A6B", "#F6F7F6", "#040C15", { kit: "away" }),
  t("Commanders", "Washington · burgundy and gold", "#FFB612", "#FFFFFF", "#040304", "#FFC645", { kit: "home" }),
  t("Commanders", "Washington · away · burgundy and gold", "#5A1414", "#841D1D", "#F8F6F5", "#300B0B", { kit: "away" }),
];
/** Teams in other leagues (MLS, CFL, WNBA, PWHL, NWSL, CPL, NLL, AHL, OHL), for the city tabs. */
const OTHER: Template[] = [
  t("Toronto FC", "Toronto · MLS · red and grey", "#B81137", "#E71545", "#030404", "#FFFFFF", { kit: "home" }),
  t("Toronto FC", "Toronto · away · MLS · red and grey", "#B81137", "#455560", "#FAF6F6", "#890D29", { kit: "away" }),
  t("Argonauts", "Toronto · CFL · oxford and cambridge blue", "#6CACE4", "#FFFFFF", "#002A5C", "#97C4EC", { kit: "home" }),
  t("Argonauts", "Toronto · away · CFL · oxford and cambridge blue", "#002A5C", "#00418F", "#F6F7F7", "#001329", { kit: "away" }),
  t("Sceptres", "Toronto · PWHL · blue and gold", "#C5A05A", "#468DE5", "#0C2D72", "#81B1ED", { kit: "home" }),
  t("Sceptres", "Toronto · away · PWHL · blue and gold", "#0C2D72", "#307FE2", "#F6F7F8", "#113FA0", { kit: "away" }),
  t("Tempo", "Toronto · WNBA · blue and red", "#6CB4EE", "#D8303A", "#0B2240", "#9ACBF3", { kit: "home" }),
  t("Tempo", "Toronto · away · WNBA · blue and red", "#0B2240", "#12396C", "#F6F7F6", "#040B14", { kit: "away" }),
  t("Rock", "Toronto · NLL · black and orange", "#FFFFFF", "#F37021", "#111111", "#F68F51", { kit: "home" }),
  t("Rock", "Toronto · away · NLL · black and orange", "#111111", "#3F3F3F", "#FCF9F6", "#883807", { kit: "away" }),
  t("Marlies", "Toronto · AHL · blue and white", "#FFFFFF", "#B3BCCE", "#00205B", "#D9DEE6", { kit: "home" }),
  t("Marlies", "Toronto · away · AHL · blue and white", "#00205B", "#00328E", "#F6F7F7", "#001742", { kit: "away" }),
  t("Redblacks", "Ottawa · CFL · red and black", "#C8102E", "#FFFFFF", "#000000", "#D6D6D6", { kit: "home" }),
  t("Redblacks", "Ottawa · away · CFL · red and black", "#C8102E", "#000000", "#FBF6F6", "#990C23", { kit: "away" }),
  t("Charge", "Ottawa · PWHL · red, black, gold", "#BC1C34", "#C7A35A", "#040404", "#FFFFFF", { kit: "home" }),
  t("Charge", "Ottawa · away · PWHL · red, black, gold", "#A6192E", "#000000", "#FAF6F6", "#7A1222", { kit: "away" }),
  t("Atlético Ottawa", "Ottawa · CPL · red and navy", "#E4002B", "#FFFFFF", "#0A1E3C", "#D6D6D6", { kit: "home" }),
  t("Atlético Ottawa", "Ottawa · away · CPL · red and navy", "#E4002B", "#0A1E3C", "#FBF6F6", "#B10021", { kit: "away" }),
  t("67's", "Ottawa · OHL · red and black", "#D11F2F", "#FFFFFF", "#000000", "#D6D6D6", { kit: "home" }),
  t("67's", "Ottawa · away · OHL · red and black", "#D11F2F", "#000000", "#FBF6F6", "#A51825", { kit: "away" }),
  t("Black Bears", "Ottawa · NLL · black and gold", "#F2A900", "#FFFFFF", "#111111", "#FFCA4F", { kit: "home" }),
  t("Black Bears", "Ottawa · away · NLL · black and gold", "#111111", "#3F3F3F", "#FCFAF5", "#6D4C00", { kit: "away" }),
  t("Fire", "Chicago · MLS · red, navy, sky", "#C5233C", "#7CCDEF", "#010207", "#FFFFFF", { kit: "home" }),
  t("Fire", "Chicago · away · MLS · red, navy, sky", "#9A1B2F", "#0A174A", "#FAF6F6", "#6F1322", { kit: "away" }),
  t("Sky", "Chicago · WNBA · sky blue and yellow", "#FFCD00", "#6CA9E6", "#164A7F", "#B2D2F2", { kit: "home" }),
  t("Sky", "Chicago · away · WNBA · sky blue and yellow", "#2375C9", "#0C2340", "#F7F9FA", "#1D61A6", { kit: "away" }),
  t("Stars FC", "Chicago · NWSL · sky blue and red", "#51AEDF", "#E31837", "#0C2340", "#89C8E9", { kit: "home" }),
  t("Stars FC", "Chicago · away · NWSL · sky blue and red", "#E31837", "#238AC0", "#F7FAFA", "#0C2340", { kit: "away" }),
  t("Wolves", "Chicago · AHL · silver, black, red", "#A4A6A8", "#C8102E", "#000000", "#CECFD0", { kit: "home" }),
  t("Wolves", "Chicago · away · AHL · silver, black, red", "#000000", "#7D8083", "#FBF6F6", "#5D5F61", { kit: "away" }),
  t("Rough Riders", "Ottawa · CFL retro · 1876–1996, red, black, white", "#C8102E", "#FFFFFF", "#000000", "#D6D6D6", { kit: "retro" }),
];
/** Every team from a city, across all leagues. */
const city = (name: string): TemplateGroup =>
  ({ label: name, templates: [...NHL, ...NBA, ...MLB, ...NFL, ...OTHER].filter((x) => x.vibe.startsWith(`${name} ·`)) });

const SETS: TemplateSet[] = [
  { label: "Everyday", groups: [
    { label: "Dark", templates: [
      t("Volt", "Lime, hot pink, sky", "#A8FF3E", "#FF3D6E", "#141416", "#2EC5FF"),
      t("Pilot", "Lime, hot pink, cyan — the original", "#A8FF3E", "#FF3D6E", "#141416", "#3DFFE8"),
      t("Neon night", "Cyan, magenta, lemon", "#2EF2FF", "#FF2ED1", "#0A0A12", "#FFE53D"),
      t("Acid", "Yellow, orange, violet", "#F5FF2E", "#FF5A1F", "#0D0D0B", "#B98CFF"),
      t("Sunset strip", "Orange, pink, teal", "#FF8A3D", "#FF3D7F", "#1A0F1F", "#3DDCC8"),
      t("Deep sea", "Teal, coral, periwinkle", "#3DFFC5", "#FF7A59", "#071A1F", "#9BB0FF"),
      t("Ultraviolet", "Purple, pink, mint", "#B48CFF", "#FF5FA2", "#120F1C", "#5CF2B8"),
      t("Ember", "Gold, fire, ice", "#FFB23D", "#FF3D3D", "#17110D", "#7FD4FF"),
      t("Blackout", "White, red, blue", "#F2F2F2", "#FF3D3D", "#000000", "#4D94FF"),
      t("Two-tone", "Periwinkle; the rest inferred", "#9DB2FF", null, "#101418"),
      t("Berlin", "Signal yellow, red, blue — transit signage", "#F0D722", "#FF3341", "#111111", "#4DA3DD", { style: BERLIN }),
    ] },
    { label: "Mid", templates: [
      t("Slate", "Frost, sand, heather", "#88C0D0", "#EBCB8B", "#2E3440", "#D3AECB"),
      t("Denim", "Yellow, coral, aqua", "#FFD23F", "#EE6C4D", "#23395B", "#8EE6DC"),
      t("Forest", "Gold, clay, sky", "#E9C46A", "#F4A261", "#1F3A2E", "#AEDBF5"),
      t("Burgundy", "Rosé, butter, mint", "#F7B2BD", "#FFD166", "#4A1C2B", "#A6EBCF"),
      t("Dusk", "Peach, mint, butter", "#FFB4A2", "#9DE0AD", "#3D3B6B", "#FFE38A"),
      t("Concrete", "Lemon, pink, sky", "#FFE066", "#FF8FA3", "#45484D", "#9AD8FF"),
      t("Fog", "Navy, red, pine", "#1E3A8A", "#B91C1C", "#C8CDD4", "#14532D"),
      t("Sage", "Pine, wine, navy", "#1F3D2B", "#8B1E3F", "#B7C9B0", "#1E2F6B"),
      t("Clay", "Plum, teal, rust", "#3B1F5C", "#0F4C5C", "#D9B8A0", "#6B260B"),
      t("Berlin", "Signal yellow, red, blue — transit signage", "#111111", "#B8000E", "#F0D722", "#004F80", { style: BERLIN }),
    ] },
    { label: "Light", templates: [
      t("Daylight", "Green, pink, violet", "#1F7A4D", "#D6336C", "#F6F4EF", "#5B3FD1"),
      t("Gig poster", "Red, blue, green", "#D7261E", "#1E4FD7", "#F3EAD6", "#0F6B4F"),
      t("Newsprint", "Black, red, blue", "#111111", "#E11D48", "#FFFFFF", "#1D4ED8"),
      t("Mint", "Teal, rust, purple", "#0F766E", "#C2410C", "#E6F4EE", "#6D28D9"),
      t("Blush", "Raspberry, violet, teal", "#BE185D", "#6D28D9", "#FCE8EE", "#0B5E57"),
      t("Sky", "Cobalt, pink, green", "#1D4ED8", "#DB2777", "#E8F0FB", "#116632"),
      t("Lemonade", "Violet, red, teal", "#7C3AED", "#DC2626", "#FFF7CC", "#0B5C73"),
      t("Peach", "Rust, teal, plum", "#C2410C", "#0E7490", "#FFE8D6", "#86198F"),
    ] },
  ] },
  { label: "Holidays", groups: [
    { label: "Through the year", templates: [
      t("Lunar new year", "Gold and jade on red", "#FFD24A", "#FF9A7A", "#5A0A0A", "#5FE0B4"),
      t("Valentine's", "Red, pink and purple", "#C9184A", "#D63384", "#FFF0F3", "#6A23B0"),
      t("St Patrick's", "Shamrock, gold and sky", "#4ADE80", "#FFD54A", "#0B2016", "#8CC4FF"),
      t("Easter", "Violet, pink and green", "#6D28D9", "#BE185D", "#F4EEFF", "#0F6630"),
      t("Pride", "Yellow, red and blue", "#FFD93D", "#FF4D6D", "#121212", "#4DA3FF"),
      t("Halloween", "Pumpkin, purple and slime", "#FF7A1A", "#B266FF", "#120D17", "#8CFF4F"),
      t("Diwali", "Marigold, magenta and teal", "#FFB020", "#FF3DA5", "#1A0B2E", "#2DD4BF"),
      t("Harvest", "Pumpkin, mustard and sage", "#FF9A3C", "#E8C04A", "#1E140C", "#A7CC94"),
      t("Hanukkah", "Blue, silver and gold", "#5AA9FF", "#B9D3F5", "#0A1838", "#FFC94D"),
      t("Christmas", "Red, gold and green", "#DC1F2A", "#FFC94D", "#0B1A12", "#3FBF6F"),
      t("Christmas morning", "Red and green on snow", "#C8102E", "#146B3A", "#FFF9F5", "#6F5000"),
      t("New year's eve", "Champagne, fuchsia and ice", "#F2C14E", "#FF3DA5", "#0A0A0F", "#5BC0FF"),
    ] },
  ] },
  { label: "Countries", groups: [
    { label: "Americas", templates: [
      t("Canada", "Red, white and pine", "#D52B1E", "#8E1B14", "#FFFFFF", "#1F5E3A"),
      t("USA", "Red, white and blue", "#E0283F", "#7DB4FF", "#0B1B3D", "#F2F2F2"),
      t("Mexico", "Green, white and red", "#006847", "#CE1126", "#FFFFFF", "#7A4A12"),
      t("Brazil", "Green, yellow and blue", "#FFDF00", "#9DBBFF", "#004D26", "#FFFFFF"),
      t("Jamaica", "Black, gold and green", "#FED100", "#2BB24C", "#0A0A0A", "#FF7A45"),
      t("Argentina", "Sky blue, white, sun gold", "#74ACDF", "#F6B40E", "#13171D", "#9DC5E9"),
    ] },
    { label: "Europe", templates: [
      t("Italy", "Green, white and red", "#007A3D", "#CD212A", "#FAFAF5", "#1F4E8C"),
      t("Germany", "Black, red and gold", "#FFCE00", "#FF4B3E", "#0E0E0E", "#F2F2F2"),
      t("Ireland", "Green, white and orange", "#3DDC84", "#FF9F43", "#0C2418", "#F5F5F0"),
      t("Sweden", "Yellow and amber on blue", "#FECC02", "#FF9F1C", "#004B87", "#A8DCFF"),
      t("United Kingdom", "Blue, red, white", "#012169", "#C8102E", "#F6F7F7", "#011950"),
      t("France", "Blue, white, red", "#002395", "#ED2939", "#F6F7F8", "#0029AF"),
      t("Spain", "Red and gold", "#C1181F", "#F1BF00", "#050303", "#FFDA4E"),
      t("Portugal", "Green, red, gold", "#00C200", "#FFCC00", "#005200", "#00EB00"),
      t("Netherlands", "Red, white, blue, orange", "#FF7F00", "#FF9933", "#21468B", "#FFC285"),
      t("Greece", "Blue and white", "#0D5EAF", "#094580", "#F6F8F9", "#07305A"),
      t("Norway", "Red field, white and blue cross", "#BA0C2F", "#FFFFFF", "#000308", "#D6D6D6"),
      t("Ukraine", "Blue and yellow", "#FFD700", "#FFE55C", "#004693", "#FFEC85"),
    ] },
    { label: "Asia and Pacific", templates: [
      t("India", "Saffron, white and green", "#FF9933", "#46C35A", "#0A0F3D", "#F2F2F2"),
      t("Japan", "Red and white", "#BC002D", "#890021", "#FAF6F6", "#600017"),
      t("South Korea", "White, red and blue, black", "#CD2E3A", "#0047A0", "#FBF7F6", "#A3252E"),
      t("Australia", "Green, gold, blue", "#FFCD00", "#00B755", "#005125", "#0AFF7B"),
      t("New Zealand", "Blue field, red stars, white", "#FFFFFF", "#B3BDD8", "#00247D", "#D9DEEC"),
    ] },
    { label: "Africa", templates: [
      t("South Africa", "Green, gold, red and blue", "#1FC77A", "#FFB612", "#0B0B0B", "#6E9BFF"),
      t("Nigeria", "Green and white", "#006E42", "#002B1A", "#F6F9F7", "#005432"),
      t("Kenya", "Red, green, black", "#D40000", "#008000", "#040404", "#00C200"),
      t("Ghana", "Red, gold, green", "#CE1126", "#FCD116", "#1A0C10", "#FDDB48"),
      t("Morocco", "Red and green", "#C1272D", "#007C40", "#00150B", "#00BE63"),
    ] },
  ] },
  { label: "Provinces", groups: [
    { label: "Provinces and territories", templates: [
      t("British Columbia", "Blue waves, setting sun, union red", "#FFC72C", "#FFFFFF", "#0C2C6B", "#FFD55F"),
      t("Alberta", "Blue field, gold and red arms", "#F2C200", "#FFFFFF", "#002395", "#FFDC4F"),
      t("Saskatchewan", "Green and gold, red lily", "#FDB813", "#FFFFFF", "#00503B", "#FDC746"),
      t("Manitoba", "Red ensign, union blue, buffalo", "#FFFFFF", "#B3BCD2", "#930E1E", "#D9DEE9"),
      t("Ontario", "Red ensign, gold and green arms", "#FFFFFF", "#F2C200", "#8D1D14", "#FDF6D9"),
      t("Québec", "Fleurdelisé blue and white", "#FFFFFF", "#B3C5E4", "#003DA5", "#D9E2F2"),
      t("New Brunswick", "Gold, red lion, blue waves", "#C8102E", "#0033A0", "#FFF3C4", "#990C23"),
      t("Nova Scotia", "White with a blue saltire", "#0036A1", "#C8102E", "#FFFFFF", "#00256E"),
      t("Prince Edward Island", "White, red and gold lion, green oaks", "#D52B1E", "#2E7D32", "#FFFFFF", "#A82218"),
      t("Newfoundland and Labrador", "White, blue, red and gold", "#003DA5", "#C8102E", "#FFFFFF", "#002A72"),
      t("Yukon", "Green, white, blue, fireweed", "#00843D", "#00539B", "#FFFFFF", "#006B31"),
      t("Northwest Territories", "Blue and white", "#FFFFFF", "#B3D1EA", "#004881", "#D9E8F5"),
      t("Nunavut", "Gold and white, red inukshuk, blue star", "#D72C20", "#E35147", "#FFFFFF", "#0055A4"),
    ] },
  ] },
  { label: "Games", tabs: true, groups: [
    // Palettes from the games' looks — colours only, no artwork.
    { label: "The Legend of Zelda", templates: [
      t("The Legend of Zelda", "1986 · cartridge gold, tunic green, red", "#F8B800", "#E04020", "#000000", "#2EB82E"),
      t("A Link to the Past", "1991 · Dark World purple, tunic green, Triforce gold", "#5FD35F", "#F0C64A", "#221838", "#8FC2F0"),
      t("Link's Awakening", "1993 · Koholint sand, sea and palm", "#2E7D32", "#B3471D", "#F6EED2", "#1E5AA8"),
      t("Ocarina of Time", "1998 · Kokiri green, ocarina blue, Sacred Realm gold", "#62C451", "#F0C33C", "#0E1A24", "#5AB0E8"),
      t("Majora's Mask", "2000 · mask orange and violet, a falling moon", "#FF8C2A", "#D86BF0", "#1A0E24", "#F2D04A"),
      t("The Wind Waker", "2002 · open sea, red sail, sunshine", "#FFD84A", "#FF6A5A", "#0A3D62", "#8FE6F2"),
      t("Twilight Princess", "2006 · twilight teal and dusk orange", "#3FD1C3", "#F28C28", "#101A1C", "#D6B05A"),
      t("Skyward Sword", "2011 · sky blue, Loftwing red, goddess gold", "#1D63B8", "#C8302A", "#EEF5FB", "#7A5C00"),
      t("Breath of the Wild", "2017 · Sheikah blue and guardian orange on slate", "#3FC8F0", "#F2A93B", "#12181C", "#A8D8A0"),
      t("Tears of the Kingdom", "2023 · Zonai green, gloom red, Zonai gold", "#52E0A4", "#F0485E", "#0F1A16", "#E8C875"),
      t("The Minish Cap", "2004 · forest, cap yellow, Picori pink", "#F6D55C", "#FF9A8A", "#2F4A2A", "#A8E0F0"),
      t("Echoes of Wisdom", "2024 · rift violet, Tri gold, echo teal", "#B994FF", "#FFD15C", "#1A1430", "#6FE0D8"),
    ] },
    { label: "Super Mario", templates: [
      t("Mario", "Cap red, overall blue, button yellow", "#04AEF1", "#E52521", "#1B0E0F", "#FBD000"),
      t("Luigi", "Cap green and overall navy", "#2B3990", "#33953D", "#F7FAF6", "#226429"),
      t("Princess Peach", "Gown pink, crown gold, gem blue", "#C61B6B", "#1C6FD1", "#FCF8F9", "#A21658"),
      t("Bowser", "Shell green, mane orange, horn yellow", "#F9D423", "#F26722", "#16210E", "#8FCB5A"),
      t("Toad", "Cap spots red, vest blue, white", "#D81A1F", "#2257A8", "#FBF7F6", "#9C1316"),
      t("Wario", "Cap yellow, overall purple, green", "#FCD200", "#5FB548", "#3A1C55", "#FFE359"),
      t("Yoshi", "Dino green, saddle red, boot orange", "#6BBE45", "#E7262B", "#131812", "#F68B1F"),
      t("Yoshi's Island", "Crayon sky, egg spots, flower pink", "#287832", "#E7262B", "#FFF8E6", "#1E5BB0"),
    ] },
    { label: "Donkey Kong", templates: [
      t("Donkey Kong", "Fur brown, tie red, banana yellow", "#D8232A", "#FFD31A", "#2A160B", "#D9A06A"),
      t("Diddy Kong", "Cap red, fur brown, star yellow", "#D8232A", "#7A4A22", "#FBF7F6", "#89161B"),
      t("Donkey Kong Country", "Jungle green, banana yellow, barrel brown", "#FFD31A", "#5CB848", "#0F2414", "#D9A06A"),
      t("Donkey Kong arcade", "1981 · girder red, ladder cyan on black", "#3CBCFC", "#F83800", "#000000", "#FCE4A0"),
    ] },
    { label: "More Nintendo", templates: [
      t("Kirby", "Puff pink, shoe red, sky blue", "#D8232A", "#E53F8D", "#FCF8F9", "#2F5FB8"),
      t("Metroid", "Power suit orange, red, visor green", "#5FD35F", "#F26B1D", "#0C0F14", "#F58B4D"),
      t("Star Fox", "Arwing blue, fur orange, silver", "#F28C28", "#3D7EE8", "#0A1226", "#C8CDD6"),
      t("Pikmin", "Red, yellow and blue leaves on soil", "#F7D11E", "#E8382F", "#1C1610", "#6E9EF0"),
      t("Splatoon", "Ink orange, ink blue, neon green", "#FA7E37", "#4A5CF0", "#141018", "#CFF622"),
    ] },
    { label: "Sly Cooper", templates: [
      t("Sly Cooper", "Thief blue, cane gold, moonlight", "#E3B23C", "#3E74D0", "#0D1530", "#C8CCD4"),
      t("Bentley", "Shell green, sweater gold, gadget blue", "#77BD40", "#E8C55A", "#132012", "#7FB0E8"),
      t("Murray", "Hippo pink, van blue, gloves yellow", "#E584B5", "#3E8EDE", "#1E1028", "#F2D04A"),
      t("Carmelita Fox", "Fur orange, Interpol blue, shock gold", "#2E5DB0", "#E06418", "#FCF9F6", "#7A5C00"),
      t("Thievius Raccoonus", "Night violet, moon yellow, rooftop blue", "#F2D04A", "#9A7BE0", "#120E24", "#4FA3E0"),
    ] },
    // The menu themes from Tony Hawk's Underground's display options.
    { label: "Tony Hawk's Underground", templates: [
      t("T.H.U.G.", "Interface · spray-can lime and red on black", "#9BE22D", "#E8382F", "#0E0E0E", "#F2F2F2"),
      t("Cloudbuster", "Interface · sky blue, cloud white, sun orange", "#1E6FC0", "#D2601A", "#EAF4FB", "#124171"),
      t("Retro Hawk", "Interface · seventies orange, mustard and brown", "#F28C28", "#F2C230", "#2A1A10", "#E8D8B8"),
      t("Chilled", "Interface · ice teal, lilac and frost", "#6FD3E8", "#B8A6F2", "#0E1E2A", "#E8F4F8"),
      t("Skullz 'N Stuff", "Interface · bone, blood red and black", "#E8E0CC", "#D3202A", "#0B0B0B", "#A89F8A"),
    ] },
    // Game consoles: their hardware and menu colours, each with a font, backdrop and motif
    // that call up its menu (pattern and type only — no logos or system artwork).
    { label: "Consoles", templates: [
      t("PlayStation", "1994 · console grey, button green, red, blue and pink", "#3DB66F", "#E0393E", "#232327", "#8FB5E0", { style: CONSOLE.ps1 }),
      t("PlayStation", "1994 · console grey, button green, red, blue and pink", "#28784B", "#C8282D", "#D2D2D0", "#17462C", { style: CONSOLE.ps1 }),
      t("Nintendo 64", "1996 · charcoal, logo red, green, blue and yellow", "#FDB913", "#E4000F", "#1E1E21", "#3DBE64", { style: CONSOLE.n64 }),
      t("Dreamcast", "1998 · white shell, swirl orange, VMU blue", "#1E5BAA", "#D55516", "#FCF8F5", "#993D0F", { style: CONSOLE.dreamcast }),
      t("Dreamcast", "1998 · white shell, swirl orange, VMU blue", "#F58F4C", "#F2711C", "#101318", "#5B95E0", { style: CONSOLE.dreamcast }),
      t("PlayStation 2", "2000 · black, deep blue glow, silver", "#3360F5", "#C9D2E8", "#05070F", "#9DB2FF", { style: CONSOLE.ps2 }),
      t("Xbox", "2001 · black shell, jewel green, lime glow", "#8CC43F", "#00A651", "#070D07", "#D5E8B8", { style: CONSOLE.xbox }),
      t("GameCube", "2001 · indigo, spice orange, platinum", "#F28C28", "#9F8FE8", "#1A1433", "#F5A658", { style: CONSOLE.gamecube }),
      t("GameCube", "2001 · indigo, spice orange, platinum", "#4B3B8F", "#C25E0C", "#E6E6EA", "#382C6B", { style: CONSOLE.gamecube }),
      t("Game Boy Advance", "2001 · indigo shell, button grey, screen green", "#B8A8F0", "#9BBC0F", "#17113A", "#CABEF4", { style: CONSOLE.gba }),
      t("PSP", "2004 · piano black, chrome, wave white", "#6AA6EA", "#E8E8EC", "#060608", "#B9CEE9", { style: CONSOLE.psp }),
      t("Xbox 360", "2005 · blade green, white shell, chrome", "#107C10", "#5C6670", "#F6F9F5", "#0D650D", { style: CONSOLE.x360 }),
      t("Xbox 360", "2005 · blade green, white shell, chrome", "#92C83E", "#F2F2F2", "#0D1A0D", "#A8D366", { style: CONSOLE.x360 }),
      t("Wii", "2006 · white, channel blue, menu grey", "#0A75A6", "#5E6266", "#F6F9FA", "#085273", { style: CONSOLE.wii }),
      t("PlayStation 3", "2006 · piano black, XMB blue, wave silver", "#71ADF2", "#D8DCE4", "#05070C", "#AED0F8", { style: CONSOLE.ps3 }),
    ] },
  ] },
  // Ends of the world: invented palettes (not from any film or game), each with a Ruin
  // backdrop, a motif and a heading font that set the mood.
  { label: "Apocalypse", tabs: true, groups: [
    { label: "Nuclear", templates: [
      t("Fallout shelter", "Civil defence yellow, shelter black, rust", "#F2C318", "#E0572B", "#16140F", "#A7B37A", { style: END.shelter }),
      t("Half-life", "Isotope green on lead grey, warning amber", "#7CFF4F", "#F5D547", "#121512", "#5FD4C4", { style: END.halflife }),
      t("Nuclear winter", "Ash white, cold steel blue, a last ember", "#2F5D8A", "#B8481F", "#E7E6E3", "#3F4C59", { style: END.winter }),
    ] },
    { label: "Undead", templates: [
      t("Outbreak", "Quarantine green, blood red, bandage", "#9BD13A", "#E0393E", "#0F1210", "#C9C3A8", { style: END.outbreak }),
      t("Dead of night", "Bone, blood and moonlight", "#E8DFC8", "#C4202B", "#0B0A0C", "#9AA1B8", { style: END.night }),
      t("Quarantine", "Clinic white, warning red, hazmat green", "#C21F1F", "#8A6500", "#F3F1EC", "#2E5B4E", { style: END.quarantine }),
    ] },
    { label: "Wasteland", templates: [
      t("Dust bowl", "Bleached sand, rust, a faded sky", "#7A2F12", "#1F4F6B", "#CDB892", "#3A2C16", { style: END.dust }),
      t("Scorched earth", "Char, ember orange, flame yellow", "#FF7A1A", "#FFC53D", "#140D0A", "#F0A08A", { style: END.scorched }),
      t("Rust belt", "Oxidised iron, verdigris, old brass", "#B5501C", "#5FB3A1", "#1A1513", "#D9B38C", { style: END.rust }),
    ] },
    { label: "Cosmic", templates: [
      t("Last light", "A dying red sun, amber dusk, violet sky", "#D93A1E", "#FFB347", "#12070A", "#C9A0DC", { style: END.lastlight }),
      t("Impact", "Meteor orange, blue-white trail, dust", "#FF9E2C", "#8FB8FF", "#0A0C14", "#E6E1D6", { style: END.impact }),
      t("Judgement day", "Vellum, gilt, blood red, storm", "#8A5A00", "#A3161C", "#F4EEDF", "#3C3550", { style: END.judgement }),
    ] },
    { label: "Collapse", templates: [
      t("Drowned world", "Flood teal, algae, a warning flare", "#3FC1C9", "#F2B134", "#07161A", "#9ED8A0", { style: END.drowned }),
      t("Wildfire smoke", "Orange haze, ash cream, ember", "#FFB347", "#F2E3C6", "#4A2414", "#FF8C5A", { style: END.wildfire }),
      t("Signal lost", "Phosphor green, alarm pink, dead-channel blue", "#38F28A", "#F23859", "#0C0F0D", "#9AA7F0", { style: END.signal }),
    ] },
  ] },
  // Space: invented palettes from the sky (no mission or film's artwork), each with a Cosmos
  // backdrop that keeps moving on its own — stars twinkle, nebulae breathe, galaxies turn.
  { label: "Space", tabs: true, groups: [
    { label: "Nebulae", templates: [
      t("Stellar nursery", "Newborn pink, starlight gold, oxygen teal", "#FF85B8", "#FFC857", "#0D0718", "#6FE3D6", { style: SPACE.nursery }),
      t("Pillars of dust", "Dust gold, hydrogen rose, deep teal", "#E8B04B", "#F29CB4", "#0B0E14", "#4FD1C5", { style: SPACE.pillars }),
      t("Veil", "Filament blue and rose on ink", "#7AA2FF", "#FF7AC8", "#080A16", "#B8F2E6", { style: SPACE.veil }),
    ] },
    { label: "Stars", templates: [
      t("Red giant", "A swollen ember sun, amber, flare", "#FF8259", "#FFB547", "#140806", "#F7C6A3", { style: SPACE.giant }),
      t("Blue supergiant", "Blue-white fire, a hot gold edge", "#5CA8FF", "#B9E2FF", "#060B18", "#FFD27A", { style: SPACE.blue }),
      t("White dwarf", "A small bright star on pale sky", "#2B4FB3", "#7A3FB8", "#F4F6FB", "#1D2A44", { style: SPACE.dwarf }),
    ] },
    { label: "Planets", templates: [
      t("Gas giant", "Storm bands of cream, rust and amber", "#E39B5B", "#F2D3A2", "#1A120C", "#E8846B", { style: SPACE.gasgiant }),
      t("Ringed world", "Pale gold rings, ice blue, dusk", "#E6C77A", "#9FB7D9", "#14131A", "#D49A6A", { style: SPACE.ringed }),
      t("Ice giant", "Methane blue, cyan cloud, frost", "#6CB0FF", "#7FE0E6", "#060E1F", "#B6C8FF", { style: SPACE.ice }),
      t("Pale blue dot", "Ocean blue, land green, sunlit dust", "#1F5FAD", "#8A5A00", "#EEF5FB", "#2F6B3A", { style: SPACE.paleblue }),
    ] },
    { label: "Deep sky", templates: [
      t("Event horizon", "Accretion amber round a black hole", "#FF9F1C", "#FFD27A", "#050505", "#7F8CFF", { style: SPACE.horizon }),
      t("Galaxy core", "Old-star gold, rose, a blue rim", "#FFCF6E", "#FF7EB6", "#0A0714", "#8BA6FF", { style: SPACE.core }),
      t("Launch window", "Plume orange, sky blue, night", "#FF8A3D", "#7CC4FF", "#0B1020", "#F2E28B", { style: SPACE.launch }),
    ] },
    { label: "Aurora", templates: [
      t("Aurora", "Curtain green and violet over the pole", "#4CFFB0", "#B07CFF", "#06111A", "#7FD4FF", { style: SPACE.aurora }),
      t("Solar wind", "Gold, cyan and rose streaming past", "#FFD166", "#5CE1E6", "#0E0B1F", "#FF8FAB", { style: SPACE.wind }),
      t("Midnight sun", "A low sun on a white night", "#B5401E", "#1F6F8B", "#F7F1E3", "#3A2E6B", { style: SPACE.midnight }),
    ] },
  ] },
  // Halloween: invented palettes (no film or game's artwork), each with a Haunt backdrop,
  // a motif and a heading font.
  { label: "Halloween", tabs: true, groups: [
    { label: "Vampire", templates: [
      t("Velvet coffin", "Blood red, gilt, black velvet", "#D7263D", "#E8B44A", "#0E0709", "#C9A3B8", { style: HAUNT.velvet }),
      t("Blood moon", "A red moon, ember, old rose", "#D92323", "#FF9A5A", "#120406", "#E39FB0", { style: HAUNT.bloodmoon }),
      t("Count's court", "Gold candlelight, claret, lilac", "#F2C14E", "#FF6B7A", "#3B0D1A", "#D9B8FF", { style: HAUNT.court }),
      t("Crypt", "Fresh blood on cold stone", "#E0243C", "#B58CFF", "#0B0A10", "#9FB0C8", { style: HAUNT.crypt }),
      t("Daybreak", "Parchment, blood and violet at dawn", "#9E1B2F", "#6B3FA0", "#F6EFE6", "#2B1B24", { style: HAUNT.daybreak }),
    ] },
    { label: "Haunted", templates: [
      t("Haunted manor", "Ghost violet, ectoplasm, lamplight", "#B98CFF", "#7CFFB2", "#0E0B14", "#FFB86B", { style: HAUNT.manor }),
      t("Séance", "Candle amber, rose, spirit lilac", "#FFB54A", "#E86A92", "#160E12", "#B7A4E8", { style: HAUNT.seance }),
      t("Ectoplasm", "Glowing mint, slime, a cold blue", "#8CFFDA", "#C6FF5C", "#08130F", "#9AB8FF", { style: HAUNT.ecto }),
    ] },
    { label: "Witching", templates: [
      t("Witching hour", "Potion violet, toad green, flame", "#8642F0", "#56F0A0", "#0C0814", "#FF9F45", { style: HAUNT.witching }),
      t("Cauldron", "Bubbling green, nightshade, brass", "#7BE34A", "#C77DFF", "#0D120A", "#FFD15C", { style: HAUNT.cauldron }),
      t("Hex", "Ink violet, verdigris, rust on vellum", "#5B21B6", "#0F766E", "#F2EEF8", "#7C2D12", { style: HAUNT.hex }),
    ] },
    { label: "Graveyard", templates: [
      t("Graveyard", "Moss, lichen lilac, bone", "#9CC46B", "#C8B6FF", "#0F1312", "#D8C7A3", { style: HAUNT.graveyard }),
      t("Moonlit mist", "Moon yellow, fog blue, heather", "#F2E6A0", "#9FD0FF", "#1F2A3A", "#C7B8E8", { style: HAUNT.moonmist }),
    ] },
    { label: "Harvest", templates: [
      t("Jack-o'-lantern", "Pumpkin, candle gold, vine green", "#FF7A00", "#FFC233", "#120A04", "#7ED957", { style: HAUNT.lantern }),
      t("Candy corn", "Orange, butter yellow, cream", "#C2410C", "#A16207", "#FFF6E5", "#3F2A14", { style: HAUNT.candycorn }),
      t("Harvest moon", "Amber moon, straw, russet", "#FFA94D", "#E8D25A", "#1C120A", "#E39A7A", { style: HAUNT.harvest }),
    ] },
  ] },
  { label: "Brands", groups: [
    // Companies' own palettes — colours only, no logos. Only the colours on a brand's own
    // site; a brand with one colour stays one colour (tonal: shades of it fill the rest).
    { label: "Brands", templates: [
      // marcone.com: logo red (Pantone 1795) and black, on white.
      t("Marcone", "Logo red and black", "#D22630", null, "#FFFFFF", null, { infer: "tonal" }),
      t("Marcone", "Logo red and black", "#D22630", null, "#000000", null, { infer: "tonal" }),
      // msupply.com: navy (Pantone 534) on white — its only colour.
      t("mSupply", "Navy on white", "#1B365D", null, "#FFFFFF", null, { infer: "tonal" }),
    ] },
  ] },
  { label: "Sports", tabs: true, groups: [
    { label: "NHL", templates: NHL },
    { label: "NBA", templates: NBA },
    { label: "MLB", templates: MLB },
    { label: "NFL", templates: NFL },
    city("Toronto"),
    city("Ottawa"),
    city("Chicago"),
  ] },
];

const same = (a: Theme, b: Theme) => {
  const [x, y] = [fullTheme(a), fullTheme(b)];
  return THEME_KEYS.every((k) => x[k].toUpperCase() === y[k].toUpperCase());
};
const isTemplate = (theme: Theme) => SETS.some((s) => s.groups.some((g) => g.templates.some((x) => same(x.theme, theme))));

/** The categories the Brand page shows; the app's default leads Everyday when it isn't a template. */
export const TEMPLATE_SETS: TemplateSet[] = isTemplate(BRAND.defaultTheme)
  ? SETS
  : SETS.map((s, i) => i > 0 ? s : { ...s, groups: [{ label: "Yours", templates: [{ name: BRAND.name, vibe: "Default", theme: BRAND.defaultTheme }] }, ...s.groups] });

/** Every group in one list (for apps whose Brand page predates categories, and the contrast report). City groups repeat league teams. */
export const TEMPLATE_GROUPS: TemplateGroup[] = TEMPLATE_SETS.flatMap((s) => s.groups);

/** True when two themes have the same colours (a missing support counts as its derived one). */
export const sameTheme = same;


/** Every template once (city tabs repeat league teams), for search and checks. */
export const ALL_TEMPLATES: Template[] = [...new Map(TEMPLATE_GROUPS.flatMap((g) => g.templates).map((x) => [`${x.name}|${x.vibe}`, x])).values()];

// ─────────────────────────────────────────────────────────────────────────────
// Families: each look once, in light, mid and dark
// ─────────────────────────────────────────────────────────────────────────────

/** One look (a palette, a team, a flag) with the templates written for it, by page tone. */
export type TemplateFamily = { key: string; name: string; vibe: string; authored: Partial<Record<PageTone, Template>>; colours: string[]; style?: TemplateStyle };
export type FamilyGroup = { label: string; families: TemplateFamily[] };
export type FamilySet = { label: string; groups: FamilyGroup[]; tabs?: boolean };

/** A team's kits and an everyday palette's tones share a name and the first part of their vibe ("Toronto · …"). */
const familyKey = (x: Template) => `${x.name}|${x.vibe.split(" · ")[0]}`;
const familyCache = new Map<string, TemplateFamily>();
function toFamilies(templates: Template[]): TemplateFamily[] {
  const out: TemplateFamily[] = [];
  for (const x of templates) {
    const key = familyKey(x);
    let f = familyCache.get(key);
    if (!f) {
      f = { key, name: x.name, vibe: x.vibe.replace(" · away", "").replace(/ · retro\b/, ""), authored: {}, colours: [] };
      familyCache.set(key, f);
    }
    const tone = toneOf(x.theme);
    if (!f.authored[tone]) f.authored[tone] = x;
    if (x.style && !f.style) f.style = x.style;
    for (const h of [x.theme.accent, x.theme.highlight, x.theme.support]) if (h && !f.colours.includes(h.toUpperCase())) f.colours.push(h.toUpperCase());
    if (!out.includes(f)) out.push(f);
  }
  return out;
}

/** The categories the Theme tab shows, one tile per look (Everyday's dark, mid and light lists are one). */
export const FAMILY_SETS: FamilySet[] = TEMPLATE_SETS.map((s) => ({
  label: s.label,
  tabs: s.tabs,
  groups: s.label === "Everyday"
    ? [{ label: "Everyday", families: toFamilies(s.groups.flatMap((g) => g.templates)) }]
    : s.groups.map((g) => ({ label: g.label, families: toFamilies(g.templates) })),
}));

/** Every look once. */
export const ALL_FAMILIES: TemplateFamily[] = [...familyCache.values()];

const made = new Map<string, Template | null>();
/** Nearest tones to try when a look can't be made in the one asked for. */
const NEAREST: Record<PageTone, PageTone[]> = { light: ["light", "mid", "dark"], mid: ["mid", "dark", "light"], dark: ["dark", "mid", "light"] };

/** The template a family shows in a tone: as written, else made from its own colours; null if it can't be (each target is checked). */
export function familyAt(f: TemplateFamily, tone: PageTone): Template | null {
  const id = `${f.key}|${tone}`;
  // A tone as written is used only if it meets every readability target; one that
  // doesn't (two colours that read as one, an accent lost on the page) is remade
  // from the look's own colours, or dropped when that can't be done either.
  const own = f.authored[tone];
  if (own && !made.has(id) && !templateIssues(own.theme).length) made.set(id, own);
  if (!made.has(id)) {
    const src = f.authored.dark ?? f.authored.mid ?? f.authored.light!;
    const theme = atTone(src.theme, tone, f.colours);
    made.set(id, theme ? { name: f.name, vibe: f.vibe, theme, ...(f.style ? { style: f.style } : {}) } : null);
  }
  return made.get(id)!;
}

/** What a tile shows for a tone: that look, or the nearest tone it comes in. */
export function familyLook(f: TemplateFamily, tone: PageTone): { template: Template; tone: PageTone } {
  for (const t of NEAREST[tone]) { const x = familyAt(f, t); if (x) return { template: x, tone: t }; }
  const any = Object.values(f.authored)[0]!;
  return { template: any, tone: toneOf(any.theme) };
}

/** The tones a family comes in. */
export const familyTones = (f: TemplateFamily): PageTone[] => PAGE_TONES.filter((t) => familyAt(f, t));
