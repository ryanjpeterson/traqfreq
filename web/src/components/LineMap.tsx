import type { CSSProperties } from 'react';
import { SECTION_MARK, SectionMark } from '@/components/jimbo-pending/SectionMark';
import { cn } from '@/lib/cn';
import { badge, MODULE_SECTION, type ModuleId } from '@/app/modules';

export type MapLine = { id: ModuleId; name: string; on: boolean };

/**
 * traqfreq's map drawing (a domain component, jimbo-ui.json `local`): each module as a line off one trunk, its
 * SectionMark, a track in its section's mark colour with two stops (squares, the motif), and its name. Off lines
 * are dashed and muted. Tokens and section colours only (C1, C9). The drawing is decorative (`aria-hidden`): the
 * page says the same in words (`summary`, for screen readers) and as a list view (L6).
 */
export function LineMap({ lines, summary }: { lines: MapLine[]; summary: string }) {
  return (
    <div>
      <p className="sr-only">{summary}</p>
      <div aria-hidden="true" data-drawing="lines" className="grid gap-3.5 border-l-[6px] border-foreground py-5 pl-3 sm:pl-6">
        {lines.map((l, i) => (
          <div key={l.id} data-line={l.id} data-state={l.on ? 'on' : 'off'}
            className="grid grid-cols-[auto_minmax(40px,1fr)_auto] items-center gap-3 [margin-inline-start:calc(var(--i)*8px)] sm:grid-cols-[auto_minmax(80px,1fr)_auto] sm:[margin-inline-start:calc(var(--i)*18px)]"
            style={{ '--i': i } as CSSProperties}>
            <SectionMark section={MODULE_SECTION[l.id]} code={badge(l.id)} size="lg" />
            {l.on ? (
              <span className={cn('flex h-2 items-center justify-around rounded-sm', SECTION_MARK[MODULE_SECTION[l.id]])}>
                <span className="size-3.5 rounded-sm border-[3px] border-foreground bg-background" />
                <span className="size-3.5 rounded-sm border-[3px] border-foreground bg-background" />
              </span>
            ) : (
              <span className="h-0 border-t-[6px] border-dashed border-subtle-foreground" />
            )}
            <span className={cn('truncate text-sm font-bold', l.on ? 'text-foreground' : 'text-muted-foreground')}>{l.name}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
