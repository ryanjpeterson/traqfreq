import type { SectionId } from '@/components/jimbo-pending/SectionMark';

/** The seven modules (lines): letter and badge number. Shared by the old kit and jimbo-ui pages (PU). */
export type ModuleId = 'L' | 'H' | 'T' | 'D' | 'M' | 'F' | 'S';

export const MODULE_IDS: ModuleId[] = ['L', 'H', 'T', 'D', 'M', 'F', 'S'];
const NUMBERS: Record<ModuleId, number> = { L: 1, H: 2, T: 3, D: 4, M: 5, F: 6, S: 0 };

/** The badge code, L1 … S0. */
export const badge = (m: ModuleId) => `${m}${NUMBERS[m]}`;

/** Each line's jimbo-ui section colour (C9; BRAND.sections in brand.config.ts, in this order). SETUP is ink: section 0. */
export const MODULE_SECTION: Record<ModuleId, SectionId> = { L: 1, H: 2, T: 3, D: 4, M: 5, F: 6, S: 0 };
