import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/kit';
import { t } from '@/copy/t';
import { MODULE_PATH } from '@/app/route';

/** jimbo-ui: nothing to show yet, and the way to SETUP (D1). */
export function SetupEmpty({ body }: { body: string }) {
  return (
    <EmptyState title={t('empty.title')} body={body}
      action={<Button asChild><Link to={MODULE_PATH.S}>{t('empty.toSetup')}</Link></Button>} />
  );
}
