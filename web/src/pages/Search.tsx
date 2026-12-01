import { Page, PageHeader } from '@/components/ui/kit';
import { t } from '@/copy/t';
import { SetupEmpty } from './SetupEmpty';

/** jimbo-ui (T31c): search has nothing to search until the library and history are read (D1). */
export function Search() {
  return (
    <Page>
      <PageHeader title={t('search.title')} />
      <SetupEmpty body={t('search.empty')} />
    </Page>
  );
}
