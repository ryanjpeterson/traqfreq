import { SectionMark } from '@/components/jimbo-pending/SectionMark';
import { LineMap } from '@/components/LineMap';
import { ModuleHead } from '@/components/ModuleHead';
import { badge, MODULE_IDS, MODULE_SECTION } from '@/app/modules';
import { t, tf, type StringKey } from '@/copy/t';

const name = (m: (typeof MODULE_IDS)[number]) => t(`module.${m}` as StringKey);

/** traqfreq's own components in the jimbo-ui config page's Style guide (jimbo-ui P5; replaced the old /kit board). */
export function appStyleGuide() {
  const lines = MODULE_IDS.map((id) => ({ id, name: name(id), on: ['L', 'H', 'T', 'S'].includes(id) }));
  return [
    {
      value: 'lines', label: t('guide.lines'),
      content: (
        <div className="space-y-8">
          <section className="space-y-3">
            <h2 className="h-section">{t('guide.marks')}</h2>
            <p className="meta">{t('guide.marksNote')}</p>
            <div className="flex flex-wrap items-center gap-2">
              {MODULE_IDS.map((m) => <SectionMark key={m} section={MODULE_SECTION[m]} code={badge(m)} size="lg" label={name(m)} />)}
            </div>
            <div className="flex flex-wrap items-end gap-3">
              {(['sm', 'md', 'lg', 'xl'] as const).map((size) => <SectionMark key={size} section={1} code={badge('L')} size={size} label={size} />)}
            </div>
          </section>
          <section className="space-y-3">
            <h2 className="h-section">{t('guide.map')}</h2>
            <p className="meta">{t('guide.mapNote')}</p>
            <LineMap lines={lines} summary={tf('map.summary', { n: lines.length, on: lines.filter((l) => l.on).map((l) => l.name).join(', '), off: lines.filter((l) => !l.on).map((l) => l.name).join(', ') })} />
          </section>
          <section className="space-y-3">
            <h2 className="h-section">{t('guide.head')}</h2>
            <p className="meta">{t('guide.headNote')}</p>
            <ModuleHead module="H" screen={t('guide.headScreen')} />
            <ModuleHead module="S" />
          </section>
        </div>
      ),
    },
  ];
}
