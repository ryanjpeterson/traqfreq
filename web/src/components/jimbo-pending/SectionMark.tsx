// jimbo-ui pending: https://github.com/ryanjpeterson/jimbo-ui/pull/11
// SectionMark, SECTION_FILL and SECTION_MARK exactly as that PR adds them to the
// reference kit (kit.tsx). Needs ./sections.css. Delete this file in the update
// that brings the release and import them from @/components/ui/kit instead.
import { cn } from "@/lib/cn";

/** One of the app's section colours (`BRAND.sections`, C9): 1–8; 0 is a section with no colour of its own, drawn in the text colour. */
export type SectionId = 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;
/** A section's fill with its foreground (text on it ≥ 4.5:1). Static class names, so Tailwind sees them. */
export const SECTION_FILL: Record<SectionId, string> = {
  0: "bg-foreground text-background",
  1: "bg-section-1 text-section-1-foreground",
  2: "bg-section-2 text-section-2-foreground",
  3: "bg-section-3 text-section-3-foreground",
  4: "bg-section-4 text-section-4-foreground",
  5: "bg-section-5 text-section-5-foreground",
  6: "bg-section-6 text-section-6-foreground",
  7: "bg-section-7 text-section-7-foreground",
  8: "bg-section-8 text-section-8-foreground",
};
/** A section's mark colour for text-free marks (bars, lines, dots): ≥ 3:1 on the page in every tone. */
export const SECTION_MARK: Record<SectionId, string> = {
  0: "bg-foreground",
  1: "bg-section-1-mark",
  2: "bg-section-2-mark",
  3: "bg-section-3-mark",
  4: "bg-section-4-mark",
  5: "bg-section-5-mark",
  6: "bg-section-6-mark",
  7: "bg-section-7-mark",
  8: "bg-section-8-mark",
};
const SECTION_MARK_SIZE = {
  sm: "h-5 min-w-5 px-1 text-10.5",
  md: "h-6 min-w-6 px-1 text-11",
  lg: "h-8 min-w-8 px-1.5 text-13",
  xl: "h-11 min-w-11 px-2 text-17",
} as const;

/**
 * A section's mark: a square in one of the app's section colours with a
 * short code in it ("A1", "3"), for apps whose sections each carry a colour
 * (a line, a department, a room). One flat fill, the kit's small radius, the
 * code in the section's foreground (S1, C9). Decorative by default (the
 * section's name is said next to it); pass `label` when it stands alone.
 */
export function SectionMark({ section, code, size = "md", label, className }: {
  section: SectionId;
  /** A short code, two or three characters. */
  code: string;
  size?: keyof typeof SECTION_MARK_SIZE;
  /** What a screen reader says when the mark stands alone; leave out when its name is next to it. */
  label?: string;
  className?: string;
}) {
  return (
    <span role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}
      // The fill's text colour and the size's text size are joined, not merged: tailwind-merge reads a theme size
      // (text-13) as a colour and would drop the section's foreground.
      className={`${SECTION_FILL[section]} ${SECTION_MARK_SIZE[size]} ${cn("inline-flex shrink-0 items-center justify-center whitespace-nowrap rounded-sm font-display font-bold leading-none tabular-nums", className)}`}>
      {code}
    </span>
  );
}
