// jimbo-ui pending: https://github.com/ryanjpeterson/jimbo-ui/pull/14
// RankedList with its counts grouped (1,234) and kept on one line, and one column on phones that never grows past
// its card; otherwise as released in 0.18.2. Removed by the update that brings the PR.
import { Link } from "react-router-dom";
import { cn } from "@/lib/cn";

export type RankedItem = {
  id: string;
  name: string;
  sub?: string;
  count: number;
  href: string;
};

const rowBase = "group flex items-center gap-3 px-4 py-3.5 min-h-[76px] transition-colors hover:bg-accent active:bg-accent sm:gap-4";

/** Leaderboard rows: rank, name, sub line, count. Two columns from sm up. */
export function RankedList({ items, unit = "item" }: { items: RankedItem[]; unit?: string }) {
  if (items.length === 0) return <p className="p-4 text-sm text-subtle-foreground">Nothing here yet.</p>;
  const rankColor = (rank: number) =>
    rank === 1 ? "text-primary" : rank === 2 ? "text-highlight" : rank === 3 ? "text-support" : "text-subtle-foreground";
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 sm:divide-x sm:divide-border">
      {[items.slice(0, Math.ceil(items.length / 2)), items.slice(Math.ceil(items.length / 2))].map((col, ci) => (
        <div key={ci} className={cn("divide-etched", ci === 1 && "border-t border-border sm:border-t-0")}>
          {col.map((item, i) => {
            const rank = ci * Math.ceil(items.length / 2) + i + 1;
            return (
              <Link key={item.id} to={item.href} className={rowBase}>
                <span className={cn("w-7 shrink-0 text-right font-display text-xl", rankColor(rank))}>{rank}</span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-15 font-semibold text-foreground group-hover:text-primary">{item.name}</p>
                  {item.sub && <p className="truncate text-sm text-subtle-foreground">{item.sub}</p>}
                </div>
                <span className="shrink-0 whitespace-nowrap text-sm font-semibold text-muted-foreground">
                  {item.count.toLocaleString()}
                  <span className="ml-1 font-normal text-subtle-foreground">{item.count === 1 ? unit : `${unit}s`}</span>
                </span>
              </Link>
            );
          })}
        </div>
      ))}
    </div>
  );
}
