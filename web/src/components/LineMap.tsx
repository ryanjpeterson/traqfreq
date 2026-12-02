import type { CSSProperties } from 'react';
import { SECTION_MARK, SectionMark, type SectionId } from '@/components/ui/kit';
import { cn } from '@/lib/cn';
import { badge, MODULE_SECTION, type ModuleId } from '@/app/modules';

/** A line of the drawing: a module (its section and code follow from its id), or, with `section` and `code`, any
 *  line (T31f: TAGS' genre map, one line per broad tag). `stops`: one per stop drawn, true for an interchange
 *  (a stop shared with a movement); left out, two plain stops. */
export type MapLine = { id: string; name: string; on: boolean; section?: SectionId; code?: string; stops?: boolean[] };

/**
 * traqfreq's map drawing (a domain component, jimbo-ui.json `local`): each line off one trunk, its SectionMark, a
 * track in its section's mark colour with its stops (squares, the motif; an interchange filled), and its name. Off
 * lines are dashed and muted. Tokens and section colours only (C1, C9). The drawing is decorative (`aria-hidden`):
 * the page says the same in words (`summary`, for screen readers) and as a list view (L6).
 */
export function LineMap({ lines, summary, drawing = 'lines' }: { lines: MapLine[]; summary: string; drawing?: string }) {
  return (
    <div>
      <p className="sr-only">{summary}</p>
      <div aria-hidden="true" data-drawing={drawing} className="grid gap-3.5 border-l-[6px] border-foreground py-5 pl-3 sm:pl-6">
        {lines.map((l, i) => {
          const section = l.section ?? MODULE_SECTION[l.id as ModuleId];
          const stops = l.stops ?? [false, false];
          return (
            <div key={l.id} data-line={l.id} data-state={l.on ? 'on' : 'off'}
              className="grid grid-cols-[auto_minmax(40px,1fr)_auto] items-center gap-3 [margin-inline-start:calc(var(--i)*8px)] sm:grid-cols-[auto_minmax(80px,1fr)_auto] sm:[margin-inline-start:calc(var(--i)*18px)]"
              style={{ '--i': i % 6 } as CSSProperties}>
              <SectionMark section={section} code={l.code ?? badge(l.id as ModuleId)} size="lg" />
              {l.on ? (
                <span className={cn('flex h-2 items-center justify-around rounded-sm', SECTION_MARK[section])}>
                  {stops.map((x, j) => (
                    <span key={j} data-stop={x ? 'interchange' : 'stop'}
                      className={cn('size-3.5 rounded-xs border-[3px] border-foreground', x ? 'bg-foreground' : 'bg-background')} />
                  ))}
                </span>
              ) : (
                <span className="h-0 border-t-[6px] border-dashed border-subtle-foreground" />
              )}
              <span className={cn('truncate text-sm font-bold', l.on ? 'text-foreground' : 'text-muted-foreground')}>{l.name}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
