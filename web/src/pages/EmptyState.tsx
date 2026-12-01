import { Button, Card, Text } from '../components/kit';
import { t } from '../copy/t';
import { MODULE_PATH } from '../app/route';

/** Old kit (until T31d/T31e): an empty state that points to SETUP (D1), for LIBRARY and HISTORY. */
export function EmptyState({ body, navigate }: { body: string; navigate: (href: string) => void }) {
  return (
    <Card>
      <div className="stack">
        <Text variant="heading">{t('empty.title')}</Text>
        <Text>{body}</Text>
        <div>
          <Button href={MODULE_PATH.S} onClick={() => navigate(MODULE_PATH.S)}>{t('empty.toSetup')}</Button>
        </div>
      </div>
    </Card>
  );
}
