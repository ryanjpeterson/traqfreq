import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Badge, Page, PageHeader, Section } from '@/components/ui/kit';
import { SectionMark } from '@/components/ui/kit';
import { LineMap } from '@/components/LineMap';
import { badge, MODULE_SECTION, type ModuleId } from '@/app/modules';
import { MODULE_PATH } from '@/app/route';
import type { ModuleSwitch } from '@/app/api';
import { t, tf, type StringKey } from '@/copy/t';

const name = (m: ModuleId) => t(`module.${m}` as StringKey);

/** Map home on jimbo-ui (T31c): the modules as lines (LineMap, with its screen-reader summary) and its list view (L6). */
export function MapHome({ modules }: { modules: ModuleSwitch[] }) {
  const on = modules.filter((m) => m.on).map((m) => name(m.id));
  const off = modules.filter((m) => !m.on).map((m) => name(m.id));
  const summary = tf('map.summary', { n: modules.length, on: on.join(', ') || t('map.none'), off: off.join(', ') || t('map.none') });
  return (
    <Page>
      <PageHeader title={t('map.title')} />
      <p className="max-w-prose text-muted-foreground">{t('map.lede')}</p>

      <Section title={t('map.drawing')}>
        {/* PX (TX5): the drawing and its spoken summary count the lines listed below (axis); the codes are names. */}
        <div data-px="axis"><LineMap lines={modules.map((m) => ({ id: m.id, name: name(m.id), on: m.on }))} summary={summary} /></div>
      </Section>

      <section aria-labelledby="map-list" className="space-y-3">
        <h2 id="map-list" className="h-section">{t('map.list')}</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {modules.map((m) => (
            <li key={m.id} className="flex">
              <Card className="w-full">
                <div className="flex flex-col gap-3 px-5">
                  <div className="flex min-w-0 items-center gap-3">
                    <span data-px="label"><SectionMark section={MODULE_SECTION[m.id]} code={badge(m.id)} size="md" /></span>
                    <h3 className="h-section min-w-0 flex-1 truncate">{name(m.id)}</h3>
                    <Badge tone={m.on ? 'accent' : 'muted'}>{t(m.on ? 'status.on' : 'status.off')}</Badge>
                  </div>
                  <p className="text-sm text-muted-foreground">{t(`desc.${m.id}` as StringKey)}</p>
                  {m.on ? (
                    <div><Button asChild><Link to={MODULE_PATH[m.id]}>{`${t('map.open')} ${name(m.id)}`}</Link></Button></div>
                  ) : (
                    <p className="meta">{t('map.offNote')}</p>
                  )}
                </div>
              </Card>
            </li>
          ))}
        </ul>
      </section>
    </Page>
  );
}
