import { Page, PageHeader } from '@/components/ui/kit';
import { t } from '@/copy/t';
import { SetupEmpty } from './SetupEmpty';

/** jimbo-ui (T31c): search has nothing to search until the library and history are read (D1). */
export function Search() {
  return (
    <Page>
      <PageHeader title={t('search.title')} />
      {/* PX (TX5): P2 is a phase's name (label). */}
      <div data-px="label"><SetupEmpty body={t('search.empty')} /></div>
    </Page>
  );
}
