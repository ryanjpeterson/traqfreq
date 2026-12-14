import { useState } from 'react';
import { List, Section, SectionMark } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { Switch } from '@/components/ui/switch';
import { TextField } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { StatusBadge } from '@/components/StatusBadge';
import { Px } from '@/components/NumLink';
import { t, tf, type StringKey } from '@/copy/t';
import { MODULES_CHANGED, switchModule, type ModuleSwitch } from '@/app/api';
import { MODULE_SECTION, badge } from '@/app/modules';
import { unixUtc } from '@/app/cutovers';
import { failure } from '@/app/imports';
import { Group, Note, Pad } from './blocks';

/** SETUP's modules: each one on or off. T45: a module with a switch (DISCOVER, off by default) is switched here with a
 *  reason, logged (`module_switch`); once set the switch decides, else TRAQFREQ_MODULES. jimbo-ui only (TextField,
 *  Switch, toast, KeyValue, StatusBadge). */
export function ModulesCard({ modules }: { modules: ModuleSwitch[] }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const why = reason.trim();
  const switchable = modules.some((m) => m.switchable);

  const flip = async (m: ModuleSwitch, on: boolean) => {
    setBusy(true);
    const r = await switchModule(m.id, on, why);
    setBusy(false);
    if (r.ok) {
      toast({ title: r.data.note });
      window.dispatchEvent(new Event(MODULES_CHANGED));
    } else toast({ title: t('setup.modules.refused'), body: failure(r, t('setup.modules.refusedBody')), tone: 'error' });
  };

  return (
    <Section title={t('setup.modules')} flush>
      {switchable && (
        <Pad><TextField label={t('setup.modules.reason')} value={reason} onChange={setReason} hint={t('setup.modules.reasonHint')} /></Pad>
      )}
      <Group label={t('setup.modules')}><List bare>
        {modules.map((m) => {
          const name = t(`module.${m.id}` as StringKey);
          const hint = !m.switchable ? undefined
            : m.set_at ? tf('setup.modules.set', { at: unixUtc(m.set_at, t('time.utc')), why: m.set_reason ?? '' })
              : t('setup.modules.fromEnv');
          return (
            <KeyValue key={m.id} hint={hint && <Px kind="setting">{hint}</Px>}
              label={<span className="inline-flex items-center gap-2" data-px="label"><SectionMark section={MODULE_SECTION[m.id]} code={badge(m.id)} size="sm" />{name}</span>}>
              <span className="inline-flex items-center gap-2">
                <StatusBadge state={m.on ? 'ready' : 'off'} label={t(m.on ? 'status.on' : 'status.off')} />
                {m.switchable && (
                  <Switch checked={m.on} onCheckedChange={(on) => flip(m, on)} disabled={!why || busy}
                    aria-label={tf('setup.modules.switch', { module: name })} />
                )}
              </span>
            </KeyValue>
          );
        })}
      </List></Group>
      <Pad><Note>{t('setup.modules.source')}</Note></Pad>
    </Section>
  );
}
