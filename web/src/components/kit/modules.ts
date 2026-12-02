import { t, type StringKey } from '../../copy/t';

import type { ModuleId } from '../../app/modules';

/** The seven modules: letter, badge number, CSS class. Colours live in the tokens (C2). The ids and codes are
 *  app/modules.ts's (shared with jimbo-ui pages during PU). */
export { MODULE_IDS, badge, type ModuleId } from '../../app/modules';
export const moduleName = (m: ModuleId) => t(`module.${m}` as StringKey);
/** Sets --line, --line-ink and --line-outline for the module (kit.css). */
export const lineClass = (m: ModuleId) => `line-${m.toLowerCase()}`;
