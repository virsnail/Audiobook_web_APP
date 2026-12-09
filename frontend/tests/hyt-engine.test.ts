// @ts-nocheck  -- run by Node (node --test tests/), not part of the browser build or svelte-check
// Unit tests for the HearYoutube N+M state machine.  Run: node --test tests/
// (Node >= 22.18 runs TypeScript directly by stripping types.)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  tick, jumpTo, seekTo, segmentAt, subtitleFor, videoTimeFor,
  type PlayState, type Segment, type Settings, type Source,
} from '../src/lib/hyt/engine.ts';

const SEGS: Segment[] = [
  { i: 0, start: 2, end: 5, en: 'one', zh: '一', tts: [0, 2] },
  { i: 1, start: 5, end: 8, en: 'two', zh: '二', tts: [2, 5] },
  { i: 2, start: 10, end: 12, en: 'three', zh: '三', tts: [5, 6] },
];
const DURATION = 14;

interface Played { source: Source; from: number; to: number; rate: number }

/** Drive the machine with a virtual player clock; return every contiguous stretch played. */
function simulate(s: Settings, zhKind: 'dub' | 'tts', opts: { pauseAt?: number; pauseTicks?: number } = {}) {
  let st: PlayState = { k: 0, phase: 'normal', rep: 0 };
  let source: Source = 'en';
  let pos = 0;
  let rate = s.x0;
  const played: Played[] = [{ source, from: 0, to: 0, rate }];
  const dt = 0.01;
  let steps = 0;
  let paused = false;
  while (!(source === 'en' && pos >= DURATION) && steps++ < 200000) {
    if (opts.pauseAt !== undefined && !paused && pos >= opts.pauseAt) {
      paused = true; // a long pause: many ticks at the same position must change nothing
      const before = JSON.stringify(st);
      for (let i = 0; i < (opts.pauseTicks ?? 1000); i++) {
        const r = tick(st, pos, SEGS, s, zhKind);
        assert.equal(r.action, null, 'a tick during a pause asked the player to move');
        st = r.state;
      }
      assert.equal(JSON.stringify(st), before, 'pause changed the state');
    }
    pos += dt * rate;
    played[played.length - 1].to = pos;
    const r = tick(st, pos, SEGS, s, zhKind);
    st = r.state;
    if (r.action) {
      source = r.action.source;
      rate = r.action.rate;
      if (r.action.seek !== null) pos = r.action.seek;
      played.push({ source, from: pos, to: pos, rate });
    }
  }
  return played.filter((p) => p.to - p.from > 0.05).map((p) => ({
    source: p.source, from: Math.round(p.from * 10) / 10, to: Math.round(p.to * 10) / 10, rate: p.rate,
  }));
}

test('N=2, M=1 with the dub: each segment EN twice, ZH once, gaps once', () => {
  const s = { N: 2, M: 1, x0: 1, xch: 1.75 };
  const got = simulate(s, 'dub');
  assert.deepEqual(got.map((p) => `${p.source}:${p.from}-${p.to}@${p.rate}`), [
    'en:0-5@1', // intro 0-2 (normal) + segment 0, 1st English (no seek between them)
    'en:2-5@1', // segment 0, 2nd English
    'zh:2-5@1.75', // segment 0, Chinese
    'en:5-8@1', // back at seg0.end = seg1.start: segment 1, 1st English
    'en:5-8@1',
    'zh:5-8@1.75',
    'en:8-12@1', // gap 8-10 played once at x0, then segment 2, 1st English
    'en:10-12@1',
    'zh:10-12@1.75',
    'en:12-14@1', // outro
  ]);
});

test('TTS mode plays the Chinese clip range, not the video range', () => {
  const got = simulate({ N: 1, M: 2, x0: 1, xch: 2 }, 'tts');
  const zh = got.filter((p) => p.source === 'zh').map((p) => `${p.from}-${p.to}`);
  assert.deepEqual(zh, ['0-2', '0-2', '2-5', '2-5', '5-6', '5-6']);
});

test('N=0 skips English repeats; M=0 skips Chinese', () => {
  const onlyZh = simulate({ N: 0, M: 1, x0: 1, xch: 1.5 }, 'dub');
  assert.equal(onlyZh.filter((p) => p.source === 'zh').length, 3);
  const onlyEn = simulate({ N: 3, M: 0, x0: 1, xch: 1.5 }, 'dub');
  assert.equal(onlyEn.filter((p) => p.source === 'zh').length, 0);
  assert.equal(onlyEn.filter((p) => p.from === 2).length, 2); // 3 plays of seg0: 0-5 then 2-5 twice
});

test('N=M=0 is plain playback in one stretch', () => {
  const got = simulate({ N: 0, M: 0, x0: 1.25, xch: 1.75 }, 'dub');
  assert.equal(got.length, 1);
  assert.equal(got[0].to, 14);
});

test('a long pause in the middle of a repeat changes nothing', () => {
  const s = { N: 2, M: 1, x0: 1, xch: 1.75 };
  assert.deepEqual(simulate(s, 'dub', { pauseAt: 6.5 }), simulate(s, 'dub'));
});

test('segmentAt picks the current or next segment', () => {
  assert.equal(segmentAt(SEGS, 0), 0);
  assert.equal(segmentAt(SEGS, 4.9), 0);
  assert.equal(segmentAt(SEGS, 5), 1);
  assert.equal(segmentAt(SEGS, 9), 2); // in the gap: next segment (keywords show seg 2)
  assert.equal(segmentAt(SEGS, 13), 3); // after the last
});

test('jumpTo and seekTo', () => {
  const s = { N: 2, M: 1, x0: 1, xch: 1.75 };
  assert.deepEqual(jumpTo(1, SEGS, s, 'dub'), { state: { k: 1, phase: 'en', rep: 1 }, action: { source: 'en', seek: 5, rate: 1 } });
  assert.deepEqual(seekTo(9, SEGS, s).state, { k: 2, phase: 'normal', rep: 0 });
  assert.deepEqual(seekTo(11, SEGS, s).state, { k: 2, phase: 'en', rep: 1 });
});

test('subtitles: Chinese phase shows Chinese only when chosen', () => {
  const zh: PlayState = { k: 0, phase: 'zh', rep: 1 };
  assert.deepEqual(subtitleFor(zh, 3, SEGS, true), { text: '一', lang: 'zh' });
  assert.deepEqual(subtitleFor(zh, 3, SEGS, false), { text: 'one', lang: 'en' });
  assert.equal(subtitleFor({ k: 2, phase: 'normal', rep: 0 }, 9, SEGS, true), null); // gap: none
});

test('TTS Chinese phase loops the segment picture', () => {
  const st: PlayState = { k: 1, phase: 'zh', rep: 1 };
  assert.equal(videoTimeFor(st, 2.5, SEGS, 'tts'), 5.5);
  assert.equal(videoTimeFor(st, 4.5, SEGS, 'tts'), 7.5);
  assert.equal(videoTimeFor(st, 7, SEGS, 'dub'), 7);
});

test('Chinese phase picture runs at the English speed, not the Chinese one (2026-12-09)', () => {
  const s = { N: 1, M: 1, x0: 1, xch: 1.75 };
  const st = { k: 1, phase: 'zh', rep: 1 };
  // dub: Chinese clock = video clock (seg 1 is 5..8)
  const seg = SEGS[1];
  const t = seg.start + 1.75; // 1 s of wall time at 1.75x
  assert.equal(videoTimeFor(st, t, SEGS, 'dub', s), seg.start + 1); // picture moved 1 s, not 1.75 s
  // without settings: the old behaviour (picture follows the audio)
  assert.equal(videoTimeFor(st, t, SEGS, 'dub'), t);
  // the picture loops inside the segment when the Chinese is longer
  const len = seg.end - seg.start;
  const far = seg.start + (len + 0.5) * 1.75;
  assert.ok(Math.abs(videoTimeFor(st, far, SEGS, 'dub', s) - (seg.start + 0.5)) < 1e-9);
});

test('M=0 with N=1..10 never enters the Chinese phase', () => {
  for (const N of [1, 3, 10]) {
    const s = { N, M: 0, x0: 1, xch: 1.75 };
    let st = { k: 0, phase: 'normal', rep: 0 };
    let r = tick(st, SEGS[0].start, SEGS, s, 'dub');
    assert.equal(r.state.phase, 'en');
    st = r.state;
    for (let rep = 1; rep < N; rep++) { r = tick(st, SEGS[0].end, SEGS, s, 'dub'); st = r.state; assert.equal(r.action.source, 'en'); }
    r = tick(st, SEGS[0].end, SEGS, s, 'dub');
    assert.equal(r.state.phase, 'normal');
    assert.equal(r.state.k, 1);
    assert.equal(r.action, null); // keeps playing English, no switch
  }
});
