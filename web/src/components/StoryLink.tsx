import { useModules } from '@/app/api';
import { storyHref, type StorySubject } from '@/app/discover';
import { t } from '@/copy/t';
import { Onward } from '@/pages/blocks';

/**
 * T46: the way from an artist's, album's, song's or style's page (LIBRARY, TAGS) to its story on DISCOVER: a block's
 * one link onward. Only while DISCOVER is switched on: an off module leaves no trace (L2). A domain component
 * (jimbo-ui.json `local`).
 */
export function StoryLink({ subject }: { subject: StorySubject }) {
  const [modules, known] = useModules();
  if (!known || !modules.find((m) => m.id === 'D')?.on) return null;
  return <div className="controls"><Onward to={storyHref(subject)} label={t('discover.story.open')} /></div>;
}
