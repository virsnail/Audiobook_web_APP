/**
 * HearYoutube N+M playback state machine (pure logic, no DOM: unit-tested in engine.test.ts).
 *
 * Timeline per semantic segment k (time ranges are on the original video clock):
 *   normal play (English, rate x0) until seg[k].start
 *   -> English  seg[k].start..end, N times (rate x0)
 *   -> Chinese  same range (dub) or seg[k].tts range (TTS), M times (rate xch)
 *   -> back to English at seg[k].end, normal play, k = k + 1
 *
 * The media files are never changed (red line RL1): every repeat is a seek.
 * The state is three numbers {k, phase, rep}; pausing never touches it, so a pause of any
 * length resumes exactly where it was.
 */

export interface Keyword {
  pos: string; // verb | noun | adj, and since 2026-12 other parts of speech (labels: page POS_LABEL)
  word: string;
  lemma: string;
  zh: string;
  cefr?: string; // B1 | B2 | C1 | C2 (K-02, 2026-12)
  near?: boolean; // borrowed from a neighbouring segment (±3) to reach six words
}

export interface Segment {
  i: number;
  start: number;
  end: number;
  en?: string;
  zh?: string;
  zh_yt?: string;
  kw?: Keyword[];
  tts?: [number, number];
}

export type Phase = 'normal' | 'en' | 'zh';
export type Source = 'en' | 'zh';

export interface PlayState {
  k: number; // index of the current or next segment (also selects the keyword panel)
  phase: Phase;
  rep: number; // 1-based repeat counter inside the phase
}

export interface Settings {
  N: number;
  M: number;
  x0: number;
  xch: number;
}

/** What the player must do after a tick. `null` = keep playing. */
export interface Action {
  source: Source;
  seek: number | null; // seconds on that source; null = no seek (continue)
  rate: number;
}

export interface TickResult {
  state: PlayState;
  action: Action | null;
  ended?: boolean;
}

const EPS = 0.02;

export function zhRange(seg: Segment, zhKind: 'dub' | 'tts'): [number, number] {
  return zhKind === 'tts' && seg.tts ? seg.tts : [seg.start, seg.end];
}

/** First segment whose end lies after t (the segment playing now or the next one). */
export function segmentAt(segs: Segment[], t: number): number {
  let lo = 0;
  let hi = segs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (segs[mid].end <= t + EPS) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function enterSegment(k: number, segs: Segment[], s: Settings, zhKind: 'dub' | 'tts'): TickResult {
  if (s.N > 0) {
    return { state: { k, phase: 'en', rep: 1 }, action: null };
  }
  if (s.M > 0) {
    return {
      state: { k, phase: 'zh', rep: 1 },
      action: { source: 'zh', seek: zhRange(segs[k], zhKind)[0], rate: s.xch },
    };
  }
  // N = M = 0: plain playback through the segment.
  return { state: { k, phase: 'normal', rep: 0 }, action: null };
}

function leaveSegment(k: number, segs: Segment[], s: Settings, switchBack: boolean): TickResult {
  const next = { k: k + 1, phase: 'normal' as Phase, rep: 0 };
  return {
    state: next,
    action: switchBack ? { source: 'en', seek: segs[k].end, rate: s.x0 } : null,
  };
}

/**
 * Advance the state machine. `t` is currentTime of the source now playing
 * (the English track in phases normal/en, the Chinese track in phase zh).
 */
export function tick(
  st: PlayState,
  t: number,
  segs: Segment[],
  s: Settings,
  zhKind: 'dub' | 'tts',
): TickResult {
  if (st.k >= segs.length) return { state: st, action: null };
  const seg = segs[st.k];

  switch (st.phase) {
    case 'normal': {
      if (s.N === 0 && s.M === 0) {
        // Plain playback: only track which segment we are in (for subtitles and keywords).
        return t >= seg.end - EPS ? { state: { k: segmentAt(segs, t), phase: 'normal', rep: 0 }, action: null }
                                  : { state: st, action: null };
      }
      if (t >= seg.start - EPS) return enterSegment(st.k, segs, s, zhKind);
      return { state: st, action: null };
    }
    case 'en': {
      if (t < seg.end - EPS) return { state: st, action: null };
      if (st.rep < s.N) {
        return { state: { ...st, rep: st.rep + 1 }, action: { source: 'en', seek: seg.start, rate: s.x0 } };
      }
      if (s.M > 0) {
        return {
          state: { k: st.k, phase: 'zh', rep: 1 },
          action: { source: 'zh', seek: zhRange(seg, zhKind)[0], rate: s.xch },
        };
      }
      return leaveSegment(st.k, segs, s, false);
    }
    case 'zh': {
      const [z0, z1] = zhRange(seg, zhKind);
      if (t < z1 - EPS) return { state: st, action: null };
      if (st.rep < s.M) {
        return { state: { ...st, rep: st.rep + 1 }, action: { source: 'zh', seek: z0, rate: s.xch } };
      }
      return leaveSegment(st.k, segs, s, true);
    }
  }
}

/** Where to put the player when the user jumps to segment k (starts its English phase). */
export function jumpTo(k: number, segs: Segment[], s: Settings, zhKind: 'dub' | 'tts'): TickResult {
  const kk = Math.max(0, Math.min(k, segs.length - 1));
  const r = enterSegment(kk, segs, s, zhKind);
  return { state: r.state, action: r.action ?? { source: 'en', seek: segs[kk].start, rate: s.x0 } };
}

/** Where to put the player when the user scrubs the timeline to t (English clock). */
export function seekTo(t: number, segs: Segment[], s: Settings): TickResult {
  const k = segmentAt(segs, t);
  const inside = k < segs.length && t >= segs[k].start;
  const state: PlayState = inside && s.N > 0 ? { k, phase: 'en', rep: 1 } : { k, phase: 'normal', rep: 0 };
  return { state, action: { source: 'en', seek: t, rate: s.x0 } };
}

/** Which source/rate belongs to a state (used on resume and when settings change). */
export function sourceFor(st: PlayState, s: Settings): { source: Source; rate: number } {
  return st.phase === 'zh' ? { source: 'zh', rate: s.xch } : { source: 'en', rate: s.x0 };
}

/** Seconds of playback until the next boundary (for a precise timer between ticks). */
export function secondsToBoundary(st: PlayState, t: number, segs: Segment[], zhKind: 'dub' | 'tts'): number {
  if (st.k >= segs.length) return Infinity;
  const seg = segs[st.k];
  if (st.phase === 'normal') return (t >= seg.start ? seg.end : seg.start) - t;
  if (st.phase === 'en') return seg.end - t;
  return zhRange(seg, zhKind)[1] - t;
}

/**
 * The video picture that belongs to the audio position.
 * English phases: the picture is the English clock. Chinese phase (dub or TTS): the picture
 * replays the segment at the English speed x0, looping if the Chinese is longer. It does not
 * follow the Chinese speed xch: at the default 1.75x the picture would race (fixed 2026-12-09).
 * Without settings (old callers) the picture runs at the Chinese audio's own speed.
 */
export function videoTimeFor(
  st: PlayState, t: number, segs: Segment[], zhKind: 'dub' | 'tts', s?: Settings,
): number {
  if (st.phase !== 'zh' || st.k >= segs.length) return t;
  const seg = segs[st.k];
  const [z0] = zhRange(seg, zhKind);
  const len = Math.max(0.1, seg.end - seg.start);
  const ratio = s && s.xch > 0 ? s.x0 / s.xch : 1;
  return seg.start + ((Math.max(0, t - z0) * ratio) % len);
}

/** Subtitle line to show (null = none). */
export function subtitleFor(
  st: PlayState,
  t: number,
  segs: Segment[],
  zhSubs: boolean,
): { text: string; lang: 'en' | 'zh' } | null {
  if (st.k >= segs.length) return null;
  const seg = segs[st.k];
  if (st.phase === 'en') return seg.en ? { text: seg.en, lang: 'en' } : null;
  if (st.phase === 'zh') {
    if (zhSubs && seg.zh) return { text: seg.zh, lang: 'zh' };
    return seg.en ? { text: seg.en, lang: 'en' } : null;
  }
  if (t >= seg.start && t < seg.end && seg.en) return { text: seg.en, lang: 'en' };
  return null;
}
