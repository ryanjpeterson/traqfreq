import type { CSSProperties } from 'react';
import { SECTION_MARK, SectionMark, type SectionId } from '@/components/ui/kit';
import { cn } from '@/lib/cn';

export type JunctionLine = { id: string; name: string; got: number };

/**
 * The Junction's drawing (a domain component, jimbo-ui.json `local`): each line as a track filled in its section's
 * mark colour by how much of the playlist it brings, all of them running into one meeting mark (the playlist).
 * Lines that bring nothing are dashed and muted. Tokens and section colours only (C1, C9). Decorative
 * (`aria-hidden`): the page says the same in words (`summary`, for screen readers) and in its list view (L6).
 */
export function JunctionDrawing({ lines, n, meet, section, code, summary }: {
  lines: JunctionLine[];
  /** The tracks asked for: a line's fill is its tracks out of this. */
  n: number;
  /** The meeting point's words ("4 tracks"). */
  meet: string;
  section: SectionId;
  code: string;
  summary: string;
}) {
  return (
    <div>
      <p className="sr-only">{summary}</p>
      <div aria-hidden="true" data-drawing="junction" className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
        <div className="grid gap-2.5 border-r-[6px] border-foreground pr-3">
          {lines.map((l, i) => (
            <div key={l.id} data-line={l.id} data-state={l.got ? 'on' : 'off'}
              className="grid grid-cols-[minmax(0,7rem)_minmax(40px,1fr)] items-center gap-3 [margin-inline-start:calc(var(--i)*6px)]"
              style={{ '--i': i % 6 } as CSSProperties}>
              <span className={cn('truncate text-sm font-bold', l.got ? 'text-foreground' : 'text-muted-foreground')}>{l.name}</span>
              {l.got ? (
                <span className="h-2 overflow-hidden rounded-sm bg-muted">
                  <span className={cn('block h-full', SECTION_MARK[section])} style={{ width: `${Math.round((100 * l.got) / Math.max(n, 1))}%` }} />
                </span>
              ) : <span className="h-0 border-t-[6px] border-dashed border-subtle-foreground" />}
            </div>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <SectionMark section={section} code={code} size="xl" />
          <span className="text-sm font-bold text-foreground">{meet}</span>
        </div>
      </div>
    </div>
  );
}
