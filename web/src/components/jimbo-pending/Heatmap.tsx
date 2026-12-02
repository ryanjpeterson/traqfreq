// jimbo-ui pending: https://github.com/ryanjpeterson/jimbo-ui/pull/14
// Heatmap with `steps` (fixed shade thresholds, e.g. a server's), `keyLabels` (what each shade means, shown in the
// key) and `data-level` on each day; it no longer needs ResizeObserver to draw. The kit's Heatmap otherwise as
// released in 0.18.2. Removed by the update that brings the PR.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/cn";

export interface HeatDay { date: string; value: number }

const HEAT_SHADES = ["bg-muted", "bg-primary-900", "bg-primary-800", "bg-primary-700", "bg-primary"];
const HEAT_DAYS = ["Mon", "", "Wed", "", "Fri", "", ""];
const HEAT_MIN_CELL = 11;
const heatWeekday = (iso: string) => (new Date(`${iso}T12:00`).getDay() + 6) % 7;

/** Steps at the 50th, 75th and 90th percentile of the days with something, so one huge day doesn't flatten the rest. */
function heatSteps(values: number[]): number[] {
  const v = values.filter((x) => x > 0).sort((a, b) => a - b);
  if (!v.length) return [1, 1, 1];
  const q = (p: number) => v[Math.min(v.length - 1, Math.floor(p * v.length))]!;
  return [q(0.5), q(0.75), q(0.9)];
}
const heatShade = (x: number, s: number[]) => (!x ? 0 : x <= s[0]! ? 1 : x <= s[1]! ? 2 : x <= s[2]! ? 3 : 4);

/**
 * A calendar heatmap: a square per day, a column per week (Monday at the
 * top), in five solid steps of the accent's shades. Days in order, oldest
 * first, one per day. Each day with something in it opens `to(date)`. Fills
 * its width and never scrolls sideways (L3): with `trim` a narrow screen
 * leaves off the earliest weeks; without it, weeks that don't fit wrap onto
 * more blocks of one width. A caption gives the totals and the key.
 * `steps` fixes the shades' thresholds (the three upper bounds of shades 1–3,
 * when they're decided elsewhere); `keyLabels` names what each of the five
 * shades means, shown in the key instead of "Less … More".
 */
export function Heatmap({ days: all, to, unit = "events", title, trim = true, steps, keyLabels }: {
  days: HeatDay[];
  /** Where a day with something in it goes; left out, days aren't links. */
  to?: (date: string) => string;
  /** What a day's value counts, for labels and the caption ("visits"). */
  unit?: string;
  /** Names the figure for screen readers. */
  title?: string;
  /** On a narrow screen, show the latest weeks that fit (off: every week, wrapping). */
  trim?: boolean;
  /** The upper bounds of shades 1, 2 and 3 (above the third: shade 4); left out, percentiles of the days. */
  steps?: [number, number, number];
  /** What each of the five shades means ("None", "1–2 a day", …), shown in the key. */
  keyLabels?: [string, string, string, string, string];
}) {
  const box = useRef<HTMLElement>(null);
  const [fit, setFit] = useState(60);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setFit(Math.max(8, Math.floor(((e?.contentRect.width ?? 600) - 28) / HEAT_MIN_CELL))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const last = all[all.length - 1];
  const keep = last ? heatWeekday(last.date) + 1 + (fit - 1) * 7 : 0;
  const days = trim && all.length > keep ? all.slice(all.length - keep) : all;
  if (!days.length) return null;
  const s = steps ?? heatSteps(all.map((d) => d.value));
  const cells: (HeatDay | null)[] = [...Array(heatWeekday(days[0]!.date)).fill(null), ...days];
  const weeks = Math.ceil(cells.length / 7);
  const months: { col: number; label: string }[] = [];
  cells.forEach((c, i) => {
    if (c && c.date.endsWith("-01")) months.push({ col: Math.floor(i / 7), label: new Date(`${c.date}T12:00`).toLocaleDateString([], { month: "short" }) });
  });
  const total = days.reduce((a, d) => a + d.value, 0);
  const active = days.filter((d) => d.value).length;
  const count = Math.max(1, Math.ceil(weeks / Math.max(fit, 1)));
  const per = Math.ceil(weeks / count);
  return (
    <figure ref={box} className="space-y-2" aria-label={title ?? `${active} days with ${unit}`}>
      <div className="space-y-3">
        {Array.from({ length: count }, (_, b) => b * per).map((from) => {
          const n = Math.min(per, weeks - from);
          return (
            <div key={from} className="grid gap-0.5 text-10 text-subtle-foreground" style={{ gridTemplateColumns: `1.75rem repeat(${per}, minmax(0, 1fr))` }}>
              <span />
              {Array.from({ length: per }, (_, k) => (
                <span key={k} className="h-3 overflow-visible whitespace-nowrap leading-3">{k < n ? months.find((x) => x.col === from + k)?.label ?? "" : ""}</span>
              ))}
              {Array.from({ length: 7 }, (_, row) => (
                <HeatRow key={row} row={row} from={from} weeks={n} cols={per} cells={cells} s={s} to={to} unit={unit} />
              ))}
            </div>
          );
        })}
      </div>
      <figcaption className="flex flex-wrap items-center justify-between gap-2 text-sm text-subtle-foreground">
        <span>{active.toLocaleString()} days with {unit} · {total.toLocaleString()} {unit}</span>
        {keyLabels ? (
          <ul className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {HEAT_SHADES.map((c, i) => (
              <li key={c} className="inline-flex items-center gap-1.5 tabular-nums">
                <span aria-hidden="true" className={cn("h-2.5 w-2.5 shrink-0 rounded-sm", c)} />
                {keyLabels[i]}
              </li>
            ))}
          </ul>
        ) : (
          <span className="inline-flex items-center gap-1" aria-hidden="true">
            Less {HEAT_SHADES.map((c) => <span key={c} className={cn("h-2.5 w-2.5 rounded-sm", c)} />)} More
          </span>
        )}
      </figcaption>
    </figure>
  );
}

function HeatRow({ row, from, weeks, cols, cells, s, to, unit }: {
  row: number; from: number; weeks: number; cols: number; cells: (HeatDay | null)[]; s: number[]; to?: (date: string) => string; unit: string;
}) {
  return (
    <>
      <span className="leading-none">{HEAT_DAYS[row]}</span>
      {Array.from({ length: cols }, (_, k) => {
        const w = from + k;
        const c = k < weeks ? cells[w * 7 + row] : null;
        if (!c) return <span key={w} />;
        const label = `${new Date(`${c.date}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short", year: "numeric" })}: ${c.value.toLocaleString()} ${unit}`;
        const level = heatShade(c.value, s);
        const cls = cn("block aspect-square w-full rounded-sm", HEAT_SHADES[level]);
        return c.value && to
          ? <Link key={w} to={to(c.date)} title={label} aria-label={label} data-level={level} className={cn(cls, "transition-opacity hover:opacity-70 active:opacity-70")} />
          : <span key={w} title={label} data-level={level} className={cls} />;
      })}
    </>
  );
}
