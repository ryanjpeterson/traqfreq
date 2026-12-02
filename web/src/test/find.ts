import { screen } from '@testing-library/react';

/** T31d: jimbo-ui pages find a block by its Section heading (role and name), not by class. */
export function section(name: string | RegExp): HTMLElement {
  return screen.getByRole('heading', { name, level: 2 }).closest('section') as HTMLElement;
}

export async function findSection(name: string | RegExp): Promise<HTMLElement> {
  return (await screen.findByRole('heading', { name, level: 2 })).closest('section') as HTMLElement;
}

/** The numbered rows (jimbo-ui's TrackRow) inside an element, in order. */
export function trackRows(el: ParentNode = document): HTMLElement[] {
  return [...el.querySelectorAll<HTMLElement>('[data-slot="track-row"]')];
}

/** A row's title (the link or text in its first line). */
export function rowTitle(row: HTMLElement): string {
  return (row.querySelector('a, p')?.textContent ?? '').trim();
}

/** A bar chart's bars, by their labels in its table for screen readers (the chart's list view, L6). */
export function barLabels(el: ParentNode): string[] {
  return [...el.querySelectorAll('tbody th')].map((th) => th.textContent ?? '');
}

/** The rows of the kit's Lists (KeyValue, TrackRow, …) inside an element, in order. */
export function listRows(el: ParentNode): HTMLElement[] {
  return [...el.querySelectorAll<HTMLElement>('.divide-etched > *')];
}

/** A bar chart by its title (the caption of its table for screen readers): the chart, with its bars' links. */
export function chart(el: HTMLElement, title: string): HTMLElement {
  const caption = [...el.querySelectorAll('caption')].find((c) => c.textContent === title);
  return caption!.closest('table')!.parentElement!.parentElement as HTMLElement;
}

/** A KeyValue row's label. */
export function rowLabel(row: HTMLElement): string | undefined {
  return row.querySelector('.font-semibold')?.textContent ?? undefined;
}
