import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Page, PageHeader } from '@/components/ui/kit';
import { t } from '@/copy/t';

/** jimbo-ui (T31c): an unknown path, or an off module's (L2). */
export function NotFound() {
  return (
    <Page>
      <PageHeader title={t('notFound.title')} actions={<Button asChild><Link to="/">{t('notFound.toMap')}</Link></Button>} />
      <p className="max-w-prose text-muted-foreground">{t('notFound.body')}</p>
    </Page>
  );
}
