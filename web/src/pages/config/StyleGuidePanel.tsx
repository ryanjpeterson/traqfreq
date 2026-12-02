/**
 * jimbo-ui config › Style guide — /jimbo-ui?tab=style
 *
 * Every shared building block, rendered with the real code in the current
 * theme. The written rules live in the jimbo-ui guide; this page is the living
 * picture of them, so it changes whenever the kit does.
 *
 * The blocks sit in sections, one shown at a time (toggles at the top), so
 * it isn't one long wall.
 *
 * jimbo-ui reference: an app adds its own domain components as `more`
 * sections.
 */

import { createContext, useContext, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { HeaderTitle } from "@/components/HeaderTitle";
import { ColorPicker } from "@/components/ColorPicker";
import {
  Autocomplete, Chevron, Columns, ColumnsPicker, FloatingBar, LinkChips, ToggleGrid, Badge, BarChart, DateBlock, KeyValue, LayoutSwitch, SwitchRow, EmptyState, EntityRow, EventRow, FeatureCarousel,
  LinkCard, List, ListGroupLabel, Loading, MediaCard, MediaGrid, Page, PageHeader, Pager, PillTabs, RankedList, SearchField, Section, SelectField, ShareSliders, Sheet, Sparkline, StatGrid, StatTile,
  Tabs, ThemeDots, Timeline, TrackRow, TrendChart, useGridColumns, useListLayout, ViewSwitch, SectionMark, SECTION_MARK, CodeBlock, Heatmap, Lede, Part, type SectionId as SectionColour, type Tone,
} from "@/components/ui/kit";
import { ConditionGroup, DateField, FileDrop, TextArea, TextField, type ConditionKind } from "@/components/ui/forms";
import { DropdownButton, JumpMenu, Menu, Popover, SearchTrigger, Tooltip } from "@/components/ui/overlays";
import { JobTile, OfflineBanner, ProgressBar, Stepper, toast, UpdateBanner, useConfirm } from "@/components/ui/feedback";
import { Accordion, DataTable, type Column, type TableSort } from "@/components/ui/data";
import { FONTS, MOTIFS, SECTIONS as SECTION_COLOURS, THEME_KEYS, themeHex } from "@/lib/theme";
import { useBrand } from "@/lib/useBrand";
import { useUrlState } from "@/lib/useUrlState";

const PLACES = ["Main hall", "Studio B", "Rooftop", "Riverside park", "Workshop room"];

/** The token mapping (globals.css): each shadcn variable, the jimbo colour it comes from, and what it's for. */
const TOKENS: { css: string; from: string; use: string }[] = [
  { css: "background", from: "bg", use: "Page" },
  { css: "card", from: "surface", use: "Cards, sheets, popovers" },
  { css: "muted", from: "surface-2", use: "Fields, tags, tracks" },
  { css: "accent", from: "surface-2", use: "Hover surface (shadcn's accent)" },
  { css: "border", from: "border", use: "Hairlines and outlines" },
  { css: "foreground", from: "text", use: "Body text" },
  { css: "muted-foreground", from: "text-muted", use: "Secondary text" },
  { css: "subtle-foreground", from: "text-subtle", use: "Labels, hints" },
  { css: "primary", from: "accent", use: "Primary actions, active state, ring" },
  { css: "primary-hover", from: "accent-hover", use: "Primary on hover" },
  { css: "primary-light", from: "accent-light", use: "Lighter shade" },
  { css: "primary-dark", from: "accent-dark", use: "Darker shade" },
  { css: "primary-foreground", from: "on-accent", use: "Text on primary fills" },
  { css: "primary-950", from: "accent-950", use: "Primary wash (done chip)" },
  { css: "highlight", from: "highlight", use: "Dates, badges, alerts" },
  { css: "highlight-foreground", from: "on-highlight", use: "Text on highlight fills" },
  { css: "highlight-950", from: "highlight-950", use: "Highlight wash (warnings)" },
  { css: "support", from: "support", use: "Page labels, avatars, third place" },
  { css: "support-foreground", from: "on-support", use: "Text on support fills" },
  { css: "support-900", from: "support-900", use: "Support wash (avatars)" },
];

const DOT = { accent: "dot-primary", highlight: "dot-highlight", support: "dot-support" } as const;
const LIT = { accent: "bg-primary text-primary-foreground", highlight: "bg-highlight text-highlight-foreground", support: "bg-support text-support-foreground" } as const;

const TONE_EXAMPLES: { tone: Tone; label: string }[] = [
  { tone: "accent", label: "Done" },
  { tone: "yellow", label: "Going" },
  { tone: "purple", label: "Maybe" },
  { tone: "red", label: "Missed" },
  { tone: "muted", label: "Cancelled" },
];

const SECTIONS = [
  { value: "brand", label: "Brand and type" },
  { value: "controls", label: "Controls" },
  { value: "forms", label: "Forms" },
  { value: "overlays", label: "Menus and overlays" },
  { value: "feedback", label: "Feedback" },
  { value: "data", label: "Tables and steps" },
  { value: "numbers", label: "Numbers and charts" },
  { value: "lists", label: "Lists" },
  { value: "states", label: "States" },
] as const;
type SectionId = (typeof SECTIONS)[number]["value"];

/** The section on show; a Block outside it renders nothing. */
const Showing = createContext<string>("brand");

function Block({ title, note, section, children }: { title: string; note?: string; section: SectionId; children: React.ReactNode }) {
  if (useContext(Showing) !== section) return null;
  return (
    <section className="space-y-3">
      <div className="px-0.5">
        <h2 className="h-section">{title}</h2>
        {note && <p className="meta mt-1">{note}</p>}
      </div>
      {children}
    </section>
  );
}

/** `more`: the app's own sections (its domain components), after the kit's. */
export function StyleGuidePanel({ more = [] }: { more?: { value: string; label: string; content: ReactNode }[] }) {
  const { theme: own, colors: theme } = useBrand();
  const hex = themeHex(theme);
  const [tab, setTab] = useState<"one" | "two">("one");
  const [pill, setPill] = useState<"a" | "b" | "c">("a");
  const [section, setSection] = useState("overview");
  const [select, setSelect] = useState<"newest" | "oldest">("newest");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(2);
  const [sheet, setSheet] = useState(false);
  const [layout, setLayout] = useListLayout("style-guide");
  const [cols, setCols] = useGridColumns("covers");
  const [picked, setPicked] = useState(false);
  const [colour, setColour] = useState("#A8FF3E");
  const [ac, setAc] = useState("");
  const [on, setOn] = useState(true);
  const [days, setDays] = useState<string[]>(["Mon", "Wed"]);
  const [bar, setBar] = useState(false);
  const [shares, setShares] = useState([30, 20, 10]);
  // The section shown is in the URL (?section=), so a refresh or a shared link opens it.
  const [showing, setShowing] = useUrlState<string>("section", "brand", [...SECTIONS.map((s) => s.value), ...more.map((m) => m.value)]);
  const extra = more.find((m) => m.value === showing);

  return (
    <Showing.Provider value={showing}>
    <div className="space-y-10">
      <div className="space-y-3">
        <p className="meta max-w-xl">The shared building blocks, live in the current theme (including a look you haven't saved yet). The rules are in the jimbo-ui guide.</p>
        <PillTabs value={showing} onChange={setShowing} options={[...SECTIONS, ...more.map(({ value, label }) => ({ value, label }))]} />
      </div>

      <Block section="brand" title="Brand" note="The app's name as header text (a dot takes the accent; on an accent top bar the name and dot are in the accent's foreground) and its colours as flat circles — two to four; a faded one is inferred.">
        <div className="rounded-xl border border-border bg-card flex flex-wrap items-center gap-6 p-5">
          <HeaderTitle size="lg" />
          <div className="rounded-lg bg-primary px-4 py-3"><HeaderTitle size="md" onAccent /></div>
          <div className="flex flex-wrap gap-3">
            {THEME_KEYS.map((k) => (
              <div key={k} className="text-center">
                <div className={`mx-auto h-12 w-12 rounded-full ${k === "background" ? "border border-border" : DOT[k]} ${own[k] ? "" : "opacity-55"}`}
                  style={k === "background" ? { background: theme[k] } : undefined} />
                <p className="mt-1.5 text-xs font-semibold capitalize">{k}</p>
                <p className="font-mono text-11 text-subtle-foreground">{own[k] ? theme[k] : "inferred"}</p>
              </div>
            ))}
          </div>
        </div>
      </Block>

      <Block section="brand" title="Shades and depth" note="Each brand colour comes lighter and darker, as a solid fill and as washes. Use them for depth, never as new colours.">
        <div className="rounded-xl border border-border bg-card space-y-4 p-5">
          {(["accent", "highlight", "support"] as const).map((k) => (
            <div key={k} className="flex items-center gap-3">
              <p className="w-16 shrink-0 text-xs font-semibold capitalize">{k}</p>
              <div className="flex min-w-0 items-center gap-1">
                {["lighter", "light", "", "dark", "darker"].map((v) => (
                  <span key={v} className="h-6 w-6 shrink-0 rounded-full"
                    style={{ background: `var(--${k === "accent" ? "primary" : k}${v ? `-${v}` : ""})` }} title={`${k === "accent" ? "primary" : k}${v ? `-${v}` : ""}`} />
                ))}
              </div>
              <span className={`${LIT[k]} ml-auto shrink-0 whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-bold`}>Fill</span>
            </div>
          ))}
        </div>
      </Block>

      <Block section="brand" title="Circles" note="Always one flat fill — no gradient, outline, ring, glow or shadow. Side by side, never overlapping. 8 px inline, 10 px status, 16 px swatches, 40–48 px editor swatches and avatars.">
        <div className="rounded-xl border border-border bg-card space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-6">
            <span className="flex items-center gap-2 text-sm"><ThemeDots /> ThemeDots (8 px)</span>
            <span className="flex items-center gap-2 text-sm"><span className="dot-support h-2 w-2" /> label dot</span>
            <span className="flex items-center gap-2 text-sm"><span className="h-2.5 w-2.5 rounded-full bg-yellow-400" /> status</span>
          </div>
          <div className="flex items-center gap-1">
            {(["dot-primary", "dot-highlight", "dot-support"] as const).map((d) => <span key={d} className={`${d} h-4 w-4 shrink-0`} />)}
            <span className="h-4 w-4 shrink-0 rounded-full border border-border bg-background" />
            <span className="ml-2 text-sm text-muted-foreground">swatches (16 px; the page colour gets a hairline border)</span>
          </div>
          <div className="flex items-center gap-3 rounded-xl border border-border bg-card p-4">
            <span className="dot-support flex h-10 w-10 items-center justify-center font-display text-support-foreground">A</span>
            <p className="text-sm font-semibold">An avatar on a card</p>
          </div>
        </div>
      </Block>

      <Block section="brand" title="Motif" note={`ThemeDots in the theme's motif — ${MOTIFS.find((m) => m.key === theme.motif)?.label ?? "Circles"} here; pick another on the Brand tab. Flat shapes side by side at the same fixed sizes as circles; empty states and brand moments only. Status dots and avatars stay circles.`}>
        <div className="rounded-xl border border-border bg-card flex flex-wrap items-center gap-6 p-5">
          {[8, 12, 16, 24].map((size) => (
            <span key={size} className="flex items-center gap-2 text-sm"><ThemeDots size={size} /> {size} px</span>
          ))}
        </div>
      </Block>

      {SECTION_COLOURS.length > 0 && (
        <Block section="brand" title="Section colours" note="This app's sections each carry a fixed colour (BRAND.sections, up to eight), the same in every look (C9). Only to mark sections — never a status, a link or the accent's job. SectionMark puts a section's code on its fill (text in its foreground, 4.5:1 or more); bars, lines and dots use its mark colour (bg-section-n-mark, 3:1 or more on the page in every tone).">
          <div className="rounded-xl border border-border bg-card flex flex-col gap-4 p-5">
            <div className="flex flex-wrap items-center gap-2">
              {SECTION_COLOURS.map((_, i) => <SectionMark key={i} section={(i + 1) as SectionColour} code={`S${i + 1}`} size="lg" label={`Section ${i + 1}`} />)}
              <SectionMark section={0} code="S0" size="lg" label="A section with no colour of its own" />
            </div>
            <div className="flex flex-wrap items-end gap-3">
              {(["sm", "md", "lg", "xl"] as const).map((size) => (
                <span key={size} className="flex items-center gap-2 text-sm"><SectionMark section={1} code="S1" size={size} /> {size}</span>
              ))}
            </div>
            <div className="flex flex-col gap-1.5" aria-hidden="true">
              {SECTION_COLOURS.map((_, i) => <span key={i} className={`h-1.5 rounded-sm ${SECTION_MARK[(i + 1) as SectionColour]}`} style={{ width: `${90 - i * 9}%` }} />)}
            </div>
          </div>
        </Block>
      )}

      <Block section="brand" title="Colour tokens" note="shadcn's variable names, each mapped once from a jimbo colour in globals.css. Use these classes, never raw hex (bg-card, text-muted-foreground, bg-primary/15 …). shadcn's accent is the hover surface; the theme's accent colour is primary.">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
          {TOKENS.map((t) => (
            <div key={t.css} className="flex items-center gap-3 rounded-xl border border-border bg-card p-2.5">
              <span className="h-9 w-9 shrink-0 rounded-lg border border-border" style={{ background: `var(--${t.css})` }} />
              <span className="min-w-0">
                <span className="block truncate font-mono text-xs font-semibold">--{t.css}</span>
                <span className="block truncate text-11 text-subtle-foreground">{hex[t.from]} · {t.from} · {t.use}</span>
              </span>
            </div>
          ))}
        </div>
      </Block>

      <Block section="brand" title="Type" note={`Headings in ${FONTS[theme.fonts.headings!]!.label} (${theme.fonts.headingsWeight}), body in ${FONTS[theme.fonts.body!]!.label} (${theme.fonts.bodyWeight}) — the theme picks the fonts, weights and spacing. Tabular figures throughout.`}>
        <div className="rounded-xl border border-border bg-card space-y-3 p-5">
          <p className="eyebrow">.eyebrow — label above a title</p>
          <p className="h-page">.h-page — Page title</p>
          <p className="h-section">.h-section — Section title</p>
          <p className="text-15">Body — 15px Inter. Plain sentences, sentence case.</p>
          <p className="meta">.meta — secondary line, 14px muted</p>
          <p className="font-display text-5xl text-primary">128</p>
        </div>
      </Block>

      <Block section="controls" title="Buttons" note="shadcn Button, softly rounded (never pills). One primary per row (K4); secondary and ghost for the rest; destructive only to confirm. One control high: default, sm, icon, icon-sm.">
        <div className="rounded-xl border border-border bg-card flex flex-wrap items-center gap-2 p-5">
          <Button>Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="destructive">Destructive</Button>
          <Button size="sm">Small</Button>
          <Button disabled>Disabled</Button>
          <a className="link-action">.link-action</a>
        </div>
      </Block>

      <Block section="controls" title="PageHeader and Back" note="On a page, PageHeader is a compact hero: the theme's colours blurred the full width, a big title, pulled up under the top bar (L11). Give each kind of page its own pattern (L12). Shown here plain, as it is inside a card. Every page below a dock tab's own page has Back to its parent — the path minus its last part (/library/import → /library) — above its eyebrow. Back lands on the parent as it was left (its tabs and filters), and the path says how far in you are. Actions are one .controls row. lede says what the page is for; updated is a freshness line for data worked out ahead of time.">
        <div className="rounded-xl border border-border bg-card p-5">
          <PageHeader plain className="mb-0" back={{ to: "/jimbo-ui", label: "jimbo-ui config" }} eyebrow="Library" title="Import"
            lede="Bring in entries from a file. Nothing is saved until you check them."
            updated={{ at: Date.now() - 12 * 60_000, note: "worked out every hour" }}
            actions={<><Button variant="secondary" size="sm">Cancel</Button><Button>Import</Button></>} />
        </div>
      </Block>

      <Block section="controls" title="Control rows" note="One control height (h-control: 44 px on phones, 40 px wider) for buttons, fields, selects and switches. In a .controls row — a PageHeader's actions, a Section's action, a field and its button — everything is that height, whatever size it was given; .control-grid lays options out in equal columns, each one control high.">
        <div className="rounded-xl border border-border bg-card space-y-4 p-5">
          <div className="controls">
            <LayoutSwitch value={layout} onChange={setLayout} />
            <Button size="sm" variant="secondary">Small, made one height</Button>
            <Button>Primary</Button>
          </div>
          <div className="flex gap-2">
            <Input className="min-w-0 flex-1" placeholder="A field and its button" />
            <Button>Go</Button>
          </div>
          <div className="control-grid">
            <SelectField label="Length" value={select} onChange={setSelect}
              options={[{ value: "newest", label: "Newest first" }, { value: "oldest", label: "Oldest first" }]} />
            <SelectField label="Order" value={select} onChange={setSelect}
              options={[{ value: "newest", label: "Newest first" }, { value: "oldest", label: "Oldest first" }]} />
            <Button variant="secondary">Shuffle</Button>
            <Button variant="secondary">Even shares</Button>
          </div>
        </div>
      </Block>

      <Block section="controls" title="ShareSliders" note="Linked sliders that split one total: moving one moves the others the other way, in proportion, so they always add up to the total and none goes past it. Each shows its percentage and amount. rebalance and normaliseShares do the sums for your own controls.">
        <div className="rounded-xl border border-border bg-card p-5">
          <ShareSliders total={60} unit="items" onChange={setShares}
            items={["First", "Second", "Third"].map((label, i) => ({ id: label, label, sub: "A share of 60", value: shares[i]! }))} />
        </div>
      </Block>

      <Block section="controls" title="Fields and filters">
        <div className="rounded-xl border border-border bg-card space-y-3 p-5">
          <SearchField value={q} onChange={setQ} placeholder="SearchField" />
          <Input placeholder="Input (shadcn)" />
          <SelectField label="SelectField" value={select} onChange={setSelect}
            options={[{ value: "newest", label: "Newest first" }, { value: "oldest", label: "Oldest first" }]} />
          <Tabs value={tab} onChange={setTab} options={[{ value: "one", label: "Tabs" }, { value: "two", label: "Segmented" }]} />
          <PillTabs value={pill} onChange={setPill} options={[{ value: "a", label: "PillTabs" }, { value: "b", label: "Filter" }, { value: "c", label: "Tags" }]} />
          <PillTabs scroll value={section} onChange={setSection}
            options={["Overview", "PillTabs scroll", "One row", "Its bar", "Always shows", "So you know", "There are more", "Past the edge"].map((l) => ({ value: l === "Overview" ? "overview" : l, label: l }))} />
          <ViewSwitch current="/jimbo-ui?tab=style" options={[{ to: "/jimbo-ui?tab=style", label: "List" }, { to: "/jimbo-ui?tab=style&view=map", label: "Map" }]} />
          <Autocomplete label="Autocomplete" value={ac} onChange={setAc} placeholder="Type a place…"
            options={PLACES.filter((p) => ac.trim() && p.toLowerCase().includes(ac.trim().toLowerCase())).map((p) => ({ id: p, label: p }))}
            onPick={(o) => setAc(o.label)} onCreate={(t) => setAc(t)} />
        </div>
      </Block>

      <Block section="controls" title="Settings rows" note="KeyValue for read-only facts (inline, or stacked on detail pages), with an optional hint for the value's source or rule; SwitchRow for on/off settings.">
        <div className="rounded-xl border border-border bg-card divide-etched overflow-hidden">
          <KeyValue label="KeyValue">Inline — label left, value right</KeyValue>
          <KeyValue label="With a hint" hint="Where the value comes from, or its rule">1,234</KeyValue>
          <KeyValue label="Stacked" layout="stacked">A small label above the value</KeyValue>
          <SwitchRow label="SwitchRow" hint="The whole row is the switch" checked={on} onChange={setOn} />
        </div>
      </Block>

      <Block section="controls" title="ColorPicker" note="Inline and touch-friendly — never the native colour input.">
        <div className="rounded-xl border border-border bg-card max-w-md p-5">
          <ColorPicker value={colour} onChange={setColour} swatches={["#A8FF3E", "#2EF2FF", "#F5FF2E", "#FF8A3D", "#B48CFF", "#3DFFC5", "#F2F2F2", "#FF3D6E"]} />
        </div>
      </Block>

      <Block section="numbers" title="Tones" note="Fixed colours for states that carry meaning; the done state uses the accent. Apps map their own statuses onto them.">
        <div className="rounded-xl border border-border bg-card flex flex-wrap gap-2 p-5">
          {TONE_EXAMPLES.map((t) => <Badge key={t.tone} tone={t.tone}>{t.label}</Badge>)}
          <Badge tone="accent" dot>With a dot</Badge>
          <Badge tone="yellow" dot live>Live — pulsing</Badge>
        </div>
      </Block>

      <Block section="numbers" title="Numbers" note="A StatTile with to is one link, the whole tile (N4).">
        <StatGrid>
          <StatTile label="StatTile · accent" value={128} accent="accent" />
          <StatTile label="StatTile · highlight" value={42} accent="highlight" />
          <StatTile label="StatTile · support" value={17} accent="support" />
          <StatTile label="StatTile · muted" value={6} sub="with a sub line" to="/jimbo-ui?tab=style" />
        </StatGrid>
      </Block>

      <Block section="numbers" title="Charts" note="Series take accent, support, highlight in that order, three at most. Tap, hover or arrow-key a chart to read a value; one series has no legend, more get named in the readout.">
        <StatGrid>
          <StatTile label="StatTile · trend" value="1.2K" accent="accent" trend={[620, 700, 810, 760, 940, 1100, 1210]} sub="A Sparkline under it" />
          <StatTile label="Sparkline · support" value={38} accent="support" trend={[44, 40, 41, 37, 39, 36, 38]} />
        </StatGrid>
        <Section title="TrendChart · one series">
          <TrendChart labels={["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]} series={[{ label: "Visits", values: [120, 180, 150, 210, 260, 240, 300] }]} />
        </Section>
        <Section title="TrendChart · two series">
          <TrendChart labels={["Wk 1", "Wk 2", "Wk 3", "Wk 4", "Wk 5", "Wk 6"]} format={(n) => `${n}m`}
            series={[{ label: "Build", values: [12, 14, 11, 16, 13, 12] }, { label: "Tests", values: [6, 7, 7, 9, 8, 6] }]} />
        </Section>
        <Columns from="sm">
          <Section title="BarChart · horizontal">
            <BarChart items={[
              { id: "a", label: "Main hall", value: 42, to: "/jimbo-ui?tab=style" },
              { id: "b", label: "Studio B", value: 27 },
              { id: "c", label: "Rooftop", value: 9 },
            ]} />
          </Section>
          <Section title="BarChart · vertical">
            <BarChart direction="vertical" tone="support" height={120}
              items={["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"].map((m, i) => ({ id: String(i), label: m, value: [3, 5, 2, 6, 8, 4, 9, 7, 5, 6, 3, 4][i]!, to: `/jimbo-ui?tab=style&month=${i + 1}` }))} />
            <p className="mt-3 text-sm text-muted-foreground">Columns: this rounded-xl border border-border bg-card has a line under its chart, and its neighbour stretches to match.</p>
          </Section>
        </Columns>
        <div className="rounded-xl border border-border bg-card flex items-center gap-4 p-4">
          <Sparkline values={[3, 4, 2, 5, 6, 5, 8]} className="w-28" />
          <p className="meta">Sparkline on its own — beside a row or in a card.</p>
        </div>
      </Block>

      <Block section="lists" title="Lists and cards" note={'Lists sit in one card; rows are at least 64px tall for thumbs. The same List shows as tiles with layout="tiles".'}>
        <Section title="List · rows or tiles" action={<LayoutSwitch value={layout} onChange={setLayout} />} plain>
          <List layout={layout}>
            <EventRow onOpen={() => setSheet(true)} date="2026-05-04" title="The same item" subtitle="As a row, or as a tile" status={{ tone: "accent", label: "Done" }} />
            <EventRow onOpen={() => setSheet(true)} date="2026-05-11" title="Another item" subtitle="LayoutSwitch picks; useListLayout remembers" />
            <EventRow onOpen={() => setSheet(true)} date="2026-05-18" title="A third" subtitle="One column on phones" status={{ tone: "yellow", label: "Running", live: true }} />
          </List>
        </Section>
        <List>
          <ListGroupLabel>ListGroupLabel</ListGroupLabel>
          <EventRow to="/jimbo-ui?tab=style" date="2026-03-22" title="EventRow — a dated item" subtitle="Second line" status={{ tone: "accent", label: "Done" }} />
          <EventRow onOpen={() => setSheet(true)} date="2026-04-02" title="EventRow that opens a sheet" subtitle="onOpen; a live status pulses" status={{ tone: "yellow", label: "Running", live: true }} />
          <EventRow to="/jimbo-ui?tab=style" date="2026-07-12" title="EventRow in select mode" subtitle="Tap to tick" selected={picked} onSelect={() => setPicked((p) => !p)} />
          <EntityRow to="/jimbo-ui?tab=style" name="EntityRow — a person or place" sub="4 items" round />
          <EntityRow to="/jimbo-ui?tab=style" name="EntityRow with avatarText" sub="The avatar shows a code or number instead of initials" avatarText="12" />
        </List>
        <List>
          <TrackRow position={1} mark={<SectionMark section={1} code="A" size="sm" />} title="TrackRow — one item of a numbered list" to="/jimbo-ui?tab=style"
            subtitle="A subtitle" facts="3 min · 2 parts" detail="Why it's here: what put it in the list, in a line or two." showLabel="Why" hideLabel="Hide" />
          <TrackRow position={2} title="TrackRow with no link or mark" subtitle="Facts move under the subtitle on phones" facts="12 kB"
            detail="The detail opens and closes in place, below the row." />
        </List>
        <Section title="List · maxHeight" count={24} plain>
          <List maxHeight={260}>
            {Array.from({ length: 24 }, (_, i) => (
              <EntityRow key={i} to="/jimbo-ui?tab=style" name={`Row ${i + 1}`} sub="Capped, so it scrolls — its bar always shows" avatarText={String(i + 1)} />
            ))}
          </List>
        </Section>
        <MediaGrid>
          <MediaCard to="/jimbo-ui?tab=style" name="MediaCard" sub="An image card" meta="3 items" />
          <MediaCard to="/jimbo-ui?tab=style" name="Portrait" sub="For posters" aspect="portrait" />
        </MediaGrid>
        <Section title="MediaGrid · columns on desktop" action={<ColumnsPicker value={cols} onChange={setCols} />} plain>
          <MediaGrid size="sm" columns={cols}>
            {Array.from({ length: 16 }, (_, i) => (
              <MediaCard key={i} to="/jimbo-ui?tab=style" name={`Cover ${i + 1}`} sub="Three across on phones" meta="12 items" aspect="square" />
            ))}
          </MediaGrid>
        </Section>
        <LinkCard to="/jimbo-ui?tab=style" eyebrow="LinkCard" title="A card that goes somewhere" sub="Eyebrow, title, sub line" accent />
        <LinkCard size="sm" to="/jimbo-ui?tab=style" eyebrow="size=sm" title="A quick way in" sub="Tighter, for a row of them" />
        <Section title="Section" count={3}>
          <p className="p-4 text-sm text-muted-foreground">A titled card for a block of related content.</p>
        </Section>
        <Section title="RankedList" flush>
          <RankedList items={[
            { id: "1", name: "Main hall", sub: "2021–2026", count: 12, href: "/jimbo-ui?tab=style" },
            { id: "2", name: "Studio B", count: 7, href: "/jimbo-ui?tab=style" },
            { id: "3", name: "Rooftop", count: 3, href: "/jimbo-ui?tab=style" },
          ]} />
        </Section>
        <div className="rounded-xl border border-border bg-card flex items-center gap-4 p-4">
          <DateBlock date="2026-10-23" showYear />
          <p className="meta">DateBlock — the ticket-style date on every dated row.</p>
        </div>
      </Block>

      <Block section="lists" title="FeatureCarousel (opt-in)" note="A home page's best items and headline facts, one at a time. Item slides show their picture large (blurred behind the hero), or a tile in the slide's colour with the initials; facts too thin for a slide each are cards on one slide. Each slide has its own colour. A round button outlined in that colour goes to the item. Timer along the top; round controls top right.">
        <FeatureCarousel pullUp={false} interval={0} label="Feature demo" slides={[
          { id: "a", tone: "highlight", eyebrow: "A year ago today", title: "The featured item", image: null, to: "/jimbo-ui?tab=style", linkLabel: "Go to item", children: "Main hall · Oct 23, 2025", stats: [{ label: "Years ago", value: 1 }, { label: "Weekday", value: "Thursday" }] },
          { id: "b", tone: "accent", eyebrow: "So far", title: "128 items", children: "Since May 2, 2019", cards: [
            { label: "Places", value: 9, sub: "Across 3 cities" },
            { label: "Years", value: 6, sub: "21 a year" },
            { label: "Busiest year", value: "2024", sub: "34 items", to: "/jimbo-ui?tab=style", tone: "support" },
            { label: "Favourite place", value: "Main hall", sub: "31 items", to: "/jimbo-ui?tab=style", tone: "support" },
          ] },
        ]} />
      </Block>

      <Block section="lists" title="Timeline" note="Milestones in order along a line, in groups. The 10 px dot sits on the line, outside the card; its colour is the kind of milestone, and the when line names it too. A milestone with a link is one tap target; its action sits under the card, outside the link.">
        <Timeline groups={[
          { label: "2026", items: [
            { id: "c", when: "Oct 2026 · Release", title: "Version two goes out", body: "The rebuild ships to everyone, with the old data carried over.", tone: "highlight", badge: <Badge tone="accent">Now</Badge>, to: "/jimbo-ui?tab=style" },
            { id: "b", when: "Mar 2026 · Milestone", title: "A thousand entries", meta: "Took 14 months", to: "/jimbo-ui?tab=style",
              action: <Button size="sm" variant="secondary">Save as a list</Button> },
          ] },
          { label: "2025", items: [
            { id: "a", when: "Jan 2025 · Started", title: "The first entry, and a title long enough to show the two-line trim at phone width before it gives up", tone: "support" },
            { id: "z", when: "Jan 2025 · Note", title: "No link: a plain card", tone: "muted" },
          ] },
        ]} />
      </Block>

      <Block section="lists" title="Part and Lede" note="A part of a long page, bigger than a Section: a rule above (none on the first), an eyebrow with a dot in its tone, a big heading, one action, a lede, then its sections. Lede on its own goes under a header that has none.">
        <Part first eyebrow="This year" title="Activity" tone="highlight" lede="What happened, and when." action={<Button variant="secondary">Export</Button>}>
          <StatGrid><StatTile label="Entries" value={312} accent="highlight" /><StatTile label="Days" value={88} /></StatGrid>
        </Part>
        <Part eyebrow="All time" title="Totals">
          <Lede>A part with no lede of its own, and a Lede under it.</Lede>
        </Part>
      </Block>

      <Block section="numbers" title="Heatmap" note="A square per day, a column per week, five solid steps of the accent's shades. Days with something in them link to their page. On phones the earliest weeks are left off, or wrap onto more blocks with trim off. steps fixes the shades' thresholds; keyLabels names each shade in the key.">
        <Heatmap unit="entries" to={() => "/jimbo-ui?tab=style"}
          days={Array.from({ length: 182 }, (_, k) => { const d = new Date(Date.UTC(2026, 4, 1) + k * 86_400_000); return { date: d.toISOString().slice(0, 10), value: (k * 7919) % 11 < 4 ? 0 : (k * 31) % 9 }; })} />
        <p className="meta mt-4">With fixed steps (decided elsewhere, e.g. by a server) and a labelled key:</p>
        <Heatmap unit="entries" trim={false} steps={[2, 4, 6]} keyLabels={["None", "1–2 a day", "3–4 a day", "5–6 a day", "7 or more"]}
          days={Array.from({ length: 91 }, (_, k) => { const d = new Date(Date.UTC(2026, 6, 1) + k * 86_400_000); return { date: d.toISOString().slice(0, 10), value: (k * 7919) % 11 < 4 ? 0 : (k * 31) % 9 }; })} />
      </Block>

      <Block section="data" title="CodeBlock" note="Text to copy as it is (a command, a config line), in monospace and wrapped, with Copy beside it. prominent when copying it is the thing to do here.">
        <CodeBlock code="npx example-cli init --dir ./data" label="Copy the command" prominent onCopy={(ok) => toast(ok ? "Copied" : { title: "The clipboard said no", tone: "error" })} />
      </Block>

      <Block section="controls" title="Picks, related links and the floating bar" note="ToggleGrid for several picks from a small set; LinkChips for related things to go to; FloatingBar for a status and its actions above the dock.">
        <Section title="ToggleGrid">
          <ToggleGrid columns={4} smColumns={7} selected={days} onToggle={(d) => setDays((xs) => (xs.includes(d) ? xs.filter((x) => x !== d) : [...xs, d]))}
            options={["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => ({ value: d, label: d }))} />
        </Section>
        <Section title="LinkChips">
          <LinkChips items={[
            { to: "/jimbo-ui?tab=style", label: "Main hall", sub: "next door", tone: "highlight" },
            { to: "/jimbo-ui?tab=style", label: "Studio B", sub: "same floor" },
            { to: "/jimbo-ui?tab=style", label: "Rooftop", sub: "3 events", tone: "support" },
          ]} />
        </Section>
        <div className="rounded-xl border border-border bg-card flex flex-wrap items-center gap-3 p-5">
          <Button variant="secondary" onClick={() => setBar((b) => !b)}>{bar ? "Hide" : "Show"} a FloatingBar</Button>
          <p className="meta">Floats above the dock; the save bar uses it too.</p>
        </div>
        {bar && <FloatingBar live actions={<Button size="sm" onClick={() => setBar(false)}>Stop</Button>}>Running · 2 of 5</FloatingBar>}
      </Block>

      <Block section="states" title="States and overlays">
        <EmptyState title="EmptyState" body="Says what's missing and what to do about it." action={<Button size="sm">An action</Button>} />
        <div className="flex h-72 flex-col rounded-2xl border border-dashed border-border p-3" aria-label="A short page in a Page frame">
          <Page className="gap-3">
            <p className="meta">Page · a short page still fills the screen: its last Section fill stretches down</p>
            <Section title="Section fill" fill><p className="text-sm text-muted-foreground">Little in it, and it reaches the bottom anyway.</p></Section>
          </Page>
        </div>
        <div className="rounded-xl border border-border bg-card overflow-hidden px-4"><Loading label="Loading — a skeleton shaped like the page" /></div>
        <div className="rounded-xl border border-border bg-card flex flex-wrap items-center gap-3 p-5">
          <Button variant="secondary" onClick={() => setSheet(true)}>Open a Sheet</Button>
          <p className="meta">The one modal: a bottom sheet on phones, a dialog on desktop.</p>
        </div>
        <Pager page={page} totalPages={5} total={120} pageSize={24} onPage={setPage} />
      </Block>

      <FormBlocks />
      <OverlayBlocks />
      <FeedbackBlocks />
      <DataBlocks />

      {extra && <section className="space-y-3">{extra.content}</section>}

      {sheet && (
        <Sheet title="Sheet" subtitle="Title, optional subtitle, scrolling body." onClose={() => setSheet(false)}>
          <div className="space-y-3 p-5">
            <p className="text-15">Close with ×, Escape, or a tap outside.</p>
            <Button className="w-full" onClick={() => setSheet(false)}>Done</Button>
          </div>
        </Sheet>
      )}
    </div>
    </Showing.Provider>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Forms, overlays, feedback and data (components/ui/forms, overlays, feedback, data)
// ─────────────────────────────────────────────────────────────────────────────

const CONDITIONS: { id: string; kind: ConditionKind; label: string }[] = [
  { id: "size", kind: "all", label: "Size: large" },
  { id: "stock", kind: "all", label: "In stock" },
  { id: "blue", kind: "any", label: "Colour: blue" },
  { id: "green", kind: "any", label: "Colour: green" },
  { id: "sale", kind: "not", label: "On sale" },
];

function FormBlocks() {
  const [name, setName] = useState("Studio B");
  const [email, setEmail] = useState("someone@");
  const [amount, setAmount] = useState("24");
  const [notes, setNotes] = useState("");
  const [date, setDate] = useState("2026-11-14");
  const [time, setTime] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [conditions, setConditions] = useState(CONDITIONS);
  const emailError = email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) ? "Add the part after the @, like example.com" : undefined;
  return (
    <>
      <Block section="forms" title="Text fields" note="A label above, a hint or an error under. Errors are inline in the highlight colour, say what to do, and keep what was typed.">
        <div className="rounded-xl border border-border bg-card grid gap-4 p-5 sm:grid-cols-2">
          <TextField label="TextField" value={name} onChange={setName} hint="A hint under the field" />
          <TextField label="With an error" type="email" value={email} onChange={setEmail} error={emailError} autoComplete="off" />
          <TextField label="Prefix and suffix" value={amount} onChange={setAmount} inputMode="decimal" prefix="$" optional
            suffix={<span className="pr-3 text-sm text-subtle-foreground">per month</span>} />
          <TextArea label="TextArea" value={notes} onChange={setNotes} maxLength={120} placeholder="Grows as you type; counts down near the limit" className="sm:row-span-2" />
        </div>
      </Block>
      <Block section="forms" title="Dates and times" note="DateField uses the platform's own picker, in the page's light or dark scheme.">
        <div className="rounded-xl border border-border bg-card grid gap-4 p-5 sm:grid-cols-2">
          <DateField label="DateField" value={date} onChange={setDate} />
          <DateField label="Time" type="time" value={time} onChange={setTime} optional />
        </div>
      </Block>
      <Block section="forms" title="FileDrop" note="Tap to pick, or drop files on it. Wrong types and files over the limit are turned away with a reason.">
        <div className="rounded-xl border border-border bg-card p-5">
          <FileDrop label="Attachments" files={files} onChange={setFiles} multiple accept="image/*,.pdf,.csv" maxSize={5 * 1024 * 1024} hint="Images, PDF or CSV, up to 5 MB each" />
        </div>
      </Block>
      <Block section="forms" title="ConditionGroup" note="A rule's conditions as rows of chips: All of narrows, Any of is an or group, Except leaves things out. Tap a chip's text to change it, its × to remove it. Empty rows aren't drawn.">
        <div className="rounded-xl border border-border bg-card space-y-3 p-5">
          <ConditionGroup rows={(["all", "any", "not"] as ConditionKind[]).map((kind) => ({
            kind,
            chips: conditions.filter((c) => c.kind === kind).map((c) => ({
              id: c.id,
              label: c.label,
              onEdit: () => toast(`Change “${c.label}”`),
              onRemove: () => setConditions((all) => all.filter((x) => x.id !== c.id)),
              removeLabel: `Remove ${c.label}`,
            })),
          }))} />
          {conditions.length < CONDITIONS.length && (
            <Button size="sm" variant="secondary" onClick={() => setConditions(CONDITIONS)}>Put them back</Button>
          )}
        </div>
      </Block>
      <Block section="forms" title="ConditionGroup, read-only" note="A rule shown, not changed: no ×. Each chip's count after its text opens what it matches; a group's own rows sit under it, indented.">
        <div className="rounded-xl border border-border bg-card p-5">
          <ConditionGroup rows={[
            { kind: "all", chips: [
              { id: "new", label: "Made after 2020", meta: "128" },
              { id: "group", label: "Group: (red or large)", meta: "41", rows: [{ kind: "any", chips: [
                { id: "red", label: "Colour: red", meta: "17" }, { id: "large", label: "Size: large", meta: "30" },
              ] }] },
            ] },
            { kind: "not", chips: [{ id: "sold", label: "Sold out", meta: "9" }] },
          ]} />
        </div>
      </Block>
    </>
  );
}

const Icon = ({ d }: { d: string }) => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
);

function OverlayBlocks() {
  const [confirm, confirmSheet] = useConfirm();
  const [sizes, setSizes] = useState<string[]>(["M"]);
  const remove = async () => {
    if (await confirm({ title: "Delete this list?", body: "Its items stay in your library; only the list goes.", confirmLabel: "Delete list", danger: true })) {
      toast({ title: "List deleted", action: { label: "Undo", onClick: () => toast("List restored") } });
    }
  };
  return (
    <>
      <Block section="overlays" title="JumpMenu" note="Pages in a series (years, months, chapters) and every page of a kind are one tap away (N7): a menu of links, the one you're on ticked. A dropdown that says where you are, or a top-bar ☰ that lists every page, grouped with headings.">
        <div className="controls">
          <JumpMenu label="Year" value="2024" items={[2026, 2025, 2024, 2023, 2022].map((y) => ({ label: String(y), to: "/jimbo-ui?tab=style", current: y === 2024 }))} />
          <JumpMenu label="Pages" value="Overview" items={[{ heading: "Numbers" }, { label: "Overview", to: "/jimbo-ui?tab=style", current: true }, { label: "By month", to: "/jimbo-ui?tab=style" }, { heading: "People" }, { label: "Everyone", to: "/jimbo-ui?tab=style" }]} />
        </div>
      </Block>

      <Block section="overlays" title="Menu" note="Actions on one thing, from the ⋯ button or any trigger. Arrow keys, Home / End and a letter move; destructive ones go last, in the highlight colour, and confirm.">
        <div className="rounded-xl border border-border bg-card divide-etched overflow-hidden">
          <div className="flex min-h-[64px] items-center gap-3 py-2 pl-4 pr-2">
            <div className="min-w-0 flex-1">
              <p className="text-15 font-semibold">A row with a Menu</p>
              <p className="text-sm text-muted-foreground">The ⋯ MoreButton opens it</p>
            </div>
            <Menu label="List actions" items={[
              { label: "Rename", icon: <Icon d="M4 20h4L19 9l-4-4L4 16v4z" />, onSelect: () => toast("Rename picked") },
              { label: "Duplicate", icon: <Icon d="M8 8h11v11H8zM5 16V5h11" />, hint: "⌘D", onSelect: () => toast("Duplicated") },
              { label: "Archive", icon: <Icon d="M4 7h16M5 7v12h14V7M10 11h4" />, disabled: true, onSelect: () => {} },
              "divider",
              { label: "Delete", icon: <Icon d="M5 7h14M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />, danger: true, onSelect: () => void remove() },
            ]} />
          </div>
          <div className="flex min-h-[64px] items-center gap-3 px-4 py-2">
            <p className="min-w-0 flex-1 text-15 font-semibold">With its own trigger</p>
            <Menu label="Sort" align="end" trigger={(p) => <DropdownButton size="sm" label="Sort" {...p}>Newest</DropdownButton>}
              items={[{ label: "Newest first", onSelect: () => toast("Newest first") }, { label: "Oldest first", onSelect: () => toast("Oldest first") }, { label: "A to Z", onSelect: () => toast("A to Z") }]} />
          </div>
        </div>
      </Block>
      <Block section="overlays" title="Popover and Tooltip" note="Popover: a few controls by their button, open while you use them. Tooltip: a label for an icon button on hover or keyboard focus — never the only place something's said.">
        <div className="rounded-xl border border-border bg-card flex flex-wrap items-center gap-3 p-5">
          <Popover label="Sizes" trigger={(p) => <DropdownButton label="Sizes" {...p}>{sizes.length ? sizes.join(", ") : "Any"}</DropdownButton>}>
            {(close) => (
              <div className="space-y-3">
                <p className="text-sm font-semibold text-muted-foreground">Show sizes</p>
                <ToggleGrid columns={4} options={["S", "M", "L", "XL"].map((v) => ({ value: v, label: v }))} selected={sizes}
                  onToggle={(v) => setSizes((xs) => (xs.includes(v) ? xs.filter((x) => x !== v) : [...xs, v]))} />
                <Button size="sm" className="w-full" onClick={close}>Done</Button>
              </div>
            )}
          </Popover>
          {[["Share", "M4 12v7h16v-7M12 3v13M7.5 7.5 12 3l4.5 4.5"], ["Download", "M4 15v4h16v-4M12 3v12M7.5 10.5 12 15l4.5-4.5"], ["Pin", "M9 4h6l-1 6 4 4H6l4-4zM12 14v6"]].map(([label, d]) => (
            <Tooltip key={label} text={label!}>
              <button type="button" aria-label={label} onClick={() => toast(`${label} picked`)}
                className="border border-border bg-card flex h-11 w-11 items-center justify-center rounded-full text-muted-foreground transition-colors hover:text-foreground"><Icon d={d!} /></button>
            </Tooltip>
          ))}
          <p className="meta">Hover or tab to the icons.</p>
        </div>
      </Block>
      <Block section="overlays" title="CommandPalette" note="Spotlight for the app, on ⌘K or Ctrl+K, a top-bar search button on phones, or a SearchTrigger on a page. Results come live from the app's providers, grouped, with thumbnails and a preview pane on wide screens. key:value filters become chips (in the showcase, try set:Holidays tone:light). Empty, it shows recent picks, suggestions and the filters; commands follow the results.">
        <div className="rounded-xl border border-border bg-card space-y-3 p-5">
          <SearchTrigger label="Search" onClick={() => document.dispatchEvent(new KeyboardEvent("keydown", { key: "k", metaKey: true }))} />
          <p className="meta">The search and its filters stay in the URL (<code>?find=</code>), so a refresh or a shared link reopens it.</p>
        </div>
      </Block>
      {confirmSheet}
    </>
  );
}

function FeedbackBlocks() {
  const [confirm, confirmSheet] = useConfirm();
  const [step, setStep] = useState(1);
  const [progress, setProgress] = useState(64);
  return (
    <>
      <Block section="feedback" title="Toasts" note="Every pop-up notice: top right, under the top bar. Each goes by itself — a few seconds, longer with an action, longest for an error — and hovering holds it. Three at most, newest on top.">
        <div className="rounded-xl border border-border bg-card flex flex-wrap gap-2 p-5">
          <Button variant="secondary" onClick={() => toast("Saved")}>Done</Button>
          <Button variant="secondary" onClick={() => toast({ title: "3 items moved", body: "To the archive.", action: { label: "Undo", onClick: () => toast("Moved back") } })}>With Undo</Button>
          <Button variant="secondary" onClick={() => toast({ title: "Syncing in the background", tone: "info" })}>Info</Button>
          <Button variant="secondary" onClick={() => toast({ title: "Couldn't save", body: "The server didn't answer. Your changes are kept here.", tone: "error", action: { label: "Retry", onClick: () => toast("Saved") } })}>Error</Button>
        </div>
      </Block>
      <Block section="feedback" title="ConfirmSheet" note="Before something destructive or surprising: the question, what survives, and the action in its own words. useConfirm() makes it one await.">
        <div className="rounded-xl border border-border bg-card flex flex-wrap gap-2 p-5">
          <Button variant="secondary" onClick={async () => { if (await confirm({ title: "Remove 3 members?", body: "They lose access now. Their past entries stay.", confirmLabel: "Remove members", danger: true })) toast("Members removed"); }}>Destructive</Button>
          <Button variant="secondary" onClick={async () => { if (await confirm({ title: "Publish the schedule?", body: "Everyone in the group gets a notification.", confirmLabel: "Publish" })) toast("Published"); }}>Surprising</Button>
        </div>
      </Block>
      <Block section="feedback" title="ProgressBar" note="How far along a job of known length is; leave out the value while the length is unknown.">
        <div className="rounded-xl border border-border bg-card space-y-5 p-5">
          <ProgressBar label="Uploading 12 photos" value={progress} />
          <ProgressBar label="size lg — the one a JobTile is about" value={progress} size="lg" />
          <ProgressBar label="Storage" value={3.2} max={5} tone="support" format={(v, m) => `${v} of ${m} GB`} />
          <ProgressBar label="Importing" />
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => setProgress((p) => Math.max(0, p - 16))}>−</Button>
            <Button size="sm" variant="secondary" onClick={() => setProgress((p) => Math.min(100, p + 16))}>+</Button>
          </div>
        </div>
      </Block>
      <Block section="feedback" title="JobTile" note={'One job in a "running now" list, in List layout="tiles": the percentage, a thick bar and the item it\'s on first; speed, time left and updated in a block below. Finished or failed, it shrinks to a badge and a note. Nothing is cut short.'}>
        <List layout="tiles">
          <JobTile title="Importing the archive" value={Math.round(progress * 34.8)} max={3480}
            current="Folder 12 · a-rather-long-file-name-that-wraps-instead-of-being-cut-short.jpg"
            facts={[{ label: "Speed", value: "4.2 items/s" }, { label: "Left", value: "about 9 min" }, { label: "Updated", value: "just now" }]} />
          <JobTile title="Building the index" current="Section 4 of 9" facts={[{ label: "Started", value: "10:42" }]} note="Length unknown until the first pass ends." />
          <JobTile title="Sorting into groups" state="done" stateLabel="Done 09:15" note="Made 14 groups from 3,480 items; 22 didn't fit any and are listed on their own." />
          <JobTile title="Looking up details" state="failed" note="The lookup service stopped answering after 57 items. It'll try again in an hour." />
        </List>
      </Block>
      <Block section="feedback" title="Banners" note="Slim bars that stick under the top bar, first thing on the page: offline (fixed yellow, with changes waiting) or a new version ready.">
        <div className="rounded-xl border border-border bg-card space-y-3 overflow-hidden p-5 [&_[role=status]]:static [&_[role=status]]:m-0 [&_[role=status]]:rounded-xl">
          <OfflineBanner forceOffline pending={2} />
          <UpdateBanner onReload={() => toast("Reloading…")} onDismiss={() => toast("Asks again next launch")} />
        </div>
      </Block>
      <Block section="data" title="Stepper" note="Where you are in two to five steps. Done steps can be revisited; phones show the current step's name under the circles.">
        <div className="rounded-xl border border-border bg-card space-y-5 p-5">
          <Stepper steps={["Account", "Details", "Invite", "Review"]} current={step} onStep={setStep} />
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={step === 0} onClick={() => setStep((s) => s - 1)}>Back</Button>
            <Button size="sm" disabled={step === 3} onClick={() => setStep((s) => s + 1)}>Next</Button>
          </div>
        </div>
      </Block>
      {confirmSheet}
    </>
  );
}

type Run = { id: string; name: string; status: Tone; label: string; when: string; minutes: number; items: number };
const RUNS: Run[] = [
  { id: "1", name: "Nightly import", status: "accent", label: "Done", when: "2026-11-02", minutes: 14, items: 1284 },
  { id: "2", name: "Thumbnails", status: "yellow", label: "Running", when: "2026-11-03", minutes: 6, items: 312 },
  { id: "3", name: "Weekly report", status: "accent", label: "Done", when: "2026-10-30", minutes: 3, items: 48 },
  { id: "4", name: "Cleanup", status: "red", label: "Failed", when: "2026-11-01", minutes: 1, items: 0 },
  { id: "5", name: "Backfill", status: "muted", label: "Cancelled", when: "2026-10-28", minutes: 22, items: 5110 },
];
const RUN_COLUMNS: Column<Run>[] = [
  { key: "name", label: "Job", primary: true, cell: (r) => r.name, sortValue: (r) => r.name },
  { key: "status", label: "Status", cell: (r) => <Badge tone={r.status} dot live={r.label === "Running"}>{r.label}</Badge>, sortValue: (r) => r.label },
  { key: "when", label: "Started", cell: (r) => new Date(`${r.when}T00:00:00Z`).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" }), sortValue: (r) => r.when },
  { key: "minutes", label: "Took", numeric: true, cell: (r) => `${r.minutes} min`, sortValue: (r) => r.minutes, hideOnPhone: true },
  { key: "items", label: "Items", numeric: true, cell: (r) => r.items.toLocaleString(), sortValue: (r) => r.items },
];

function DataBlocks() {
  // The sort is in the URL (?sort=items-desc), like any view state.
  const [rawSort, setRawSort] = useUrlState("sort", "when-desc");
  const [key, dir] = rawSort.split("-") as [string, "asc" | "desc"];
  const sort: TableSort = { key, dir: dir === "asc" ? "asc" : "desc" };
  return (
    <>
      <Block section="data" title="DataTable" note="A sortable table on desktop; a row per record on phones, the primary column as its title. The sort lives in the URL.">
        <DataTable caption="Recent jobs" columns={RUN_COLUMNS} rows={RUNS} rowKey={(r) => r.id} rowTo={() => "/jimbo-ui?tab=style&section=data"}
          sort={sort} onSort={(s) => setRawSort(`${s.key}-${s.dir}`)} />
      </Block>
      <Block section="data" title="Accordion" note="Sections that fold — FAQs, advanced settings. One open at a time unless multiple. Native details, so the keyboard and find-in-page just work.">
        <Accordion defaultOpen="a" items={[
          { id: "a", title: "What does it keep?", sub: "One open at a time", content: "Only what you add. Nothing leaves this device unless you turn on sync." },
          { id: "b", title: "Can I move my data?", content: "Export everything as a file from Settings, and import it in another copy of the app." },
          { id: "c", title: "Advanced", sub: "Most people won't need these", content: "Debug logging, the cache size and the server address." },
        ]} />
      </Block>
    </>
  );
}

