import type { ReactNode } from 'react';
import { PageHeader, SectionMark } from '@/components/ui/kit';
import { badge, MODULE_SECTION, type ModuleId } from '@/app/modules';
import { MODULE_PATH } from '@/app/route';
import { t, type StringKey } from '@/copy/t';

/**
 * A module page's head on jimbo-ui (replaces the old kit's Band): a PageHeader whose eyebrow is the line's
 * SectionMark and, on a screen inside the module, the module's name; the title is the screen, or the module's
 * name on its own page. `back` (T31d): the page above, defaulting to the module's own page ("Back to LIBRARY");
 * `lede` says what the page is for. A domain component (jimbo-ui.json `local`).
 */
export function ModuleHead({ module, screen, back, lede, actions }: {
  module: ModuleId;
  screen?: string;
  /** true: back to the module's page; or a page of its own. */
  back?: true | { to: string; label: string };
  lede?: ReactNode;
  actions?: ReactNode;
}) {
  const name = t(`module.${module}` as StringKey);
  return (
    <PageHeader
      eyebrow={<span className="inline-flex items-center gap-2" data-px="label"><SectionMark section={MODULE_SECTION[module]} code={badge(module)} size="sm" />{screen ? name : null}</span>}
      title={<span data-px="label">{screen ?? name}</span>}
      back={back === true ? { to: MODULE_PATH[module], label: name } : back}
      lede={lede}
      actions={actions}
    />
  );
}
