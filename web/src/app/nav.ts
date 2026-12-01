import type { ModuleSwitch } from './api';
import type { ModuleId } from './modules';

/** L1: LIBRARY, the switched-on modules in order, SETUP. Off modules leave no trace (L2). */
export function navModules(modules: ModuleSwitch[]): ModuleId[] {
  const on = new Set(modules.filter((m) => m.on).map((m) => m.id));
  const middle = (['H', 'T', 'D', 'M', 'F'] as ModuleId[]).filter((m) => on.has(m));
  return ['L', ...middle, 'S'];
}

/** L3: the dock holds five at most: LIBRARY, up to two modules, the map (the way to every line), SETUP. */
export function phoneModules(modules: ModuleSwitch[]): ModuleId[] {
  const middle = navModules(modules).slice(1, -1);
  return ['L', ...middle.slice(0, 2), 'S'];
}
