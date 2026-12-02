import { PageHeader } from '@/components/ui/kit';
import { SectionMark } from '@/components/jimbo-pending/SectionMark';
import { badge, MODULE_SECTION, type ModuleId } from '@/app/modules';
import { t, type StringKey } from '@/copy/t';

/**
 * A module page's head on jimbo-ui (replaces the old kit's Band): a PageHeader whose eyebrow is the line's
 * SectionMark and, on a screen inside the module, the module's name; the title is the screen, or the module's
 * name on its own page. A domain component (jimbo-ui.json `local`).
 */
export function ModuleHead({ module, screen }: { module: ModuleId; screen?: string }) {
  const name = t(`module.${module}` as StringKey);
  return (
    <PageHeader
      eyebrow={<span className="inline-flex items-center gap-2"><SectionMark section={MODULE_SECTION[module]} code={badge(module)} size="sm" />{screen ? name : null}</span>}
      title={screen ?? name}
    />
  );
}
