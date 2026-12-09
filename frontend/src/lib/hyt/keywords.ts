/**
 * Key words to show for one segment, without the words the user already knows.
 *
 * The package (K-02) already holds up to six words per segment: the segment's own words, then
 * words borrowed from segments ±3 (`near: true`). Once the user marks words as known, the list
 * is rebuilt here from the OWN words only: own words of segment k first (spoken order), then
 * own words of k-1, k+1, k-2, k+2 … (nearest first, earlier first at equal distance), up to
 * `reach` segments away, skipping known lemmas and duplicates, capped at `max`. With nothing
 * known this reproduces the worker's list for reach 3; a larger reach keeps six words on screen
 * after some are marked known. A borrowed word keeps the meaning from its home segment.
 */
import type { Keyword, Segment } from './engine';

export interface ShownKeyword extends Keyword {
  home: number; // index of the segment the word was spoken in
}

export function keywordsFor(
  segs: Segment[], k: number, known: ReadonlySet<string>, max = 6, reach = 6,
): ShownKeyword[] {
  const out: ShownKeyword[] = [];
  const seen = new Set<string>();
  const take = (j: number, near: boolean) => {
    for (const w of segs[j]?.kw ?? []) {
      if (out.length >= max) return;
      const lemma = w.lemma.toLowerCase();
      if (w.near || known.has(lemma) || seen.has(lemma)) continue;
      seen.add(lemma);
      out.push({ ...w, near: near || undefined, home: j });
    }
  };
  if (k < 0 || k >= segs.length) return out;
  take(k, false);
  for (let d = 1; d <= reach && out.length < max; d++) {
    if (k - d >= 0) take(k - d, true);
    if (k + d < segs.length) take(k + d, true);
  }
  return out;
}

/** The segment's own words (for the transcript), without known ones. */
export function ownKeywords(seg: Segment | undefined, known: ReadonlySet<string>): Keyword[] {
  return (seg?.kw ?? []).filter((w) => !w.near && !known.has(w.lemma.toLowerCase()));
}
