import { Page } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import type { ModuleId } from '@/app/modules';
import { t, type StringKey } from '@/copy/t';
import { SetupEmpty } from './SetupEmpty';

/** jimbo-ui (T31c): a switched-on module with nothing to show yet. Empty states point to SETUP (D1). */
export function ModulePage({ module }: { module: Exclude<ModuleId, 'S'> }) {
  return (
    <Page>
      <ModuleHead module={module} />
      <SetupEmpty body={t(`empty.${module}` as StringKey)} />
    </Page>
  );
}
