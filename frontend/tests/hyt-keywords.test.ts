// @ts-nocheck  -- run by Node (node --test tests/), not part of the browser build or svelte-check
// Unit tests for the key-word list after "I know it" (src/lib/hyt/keywords.ts).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { keywordsFor, ownKeywords } from '../src/lib/hyt/keywords.ts';

const kw = (lemma: string, near = false) => ({ pos: 'noun', word: lemma, lemma, zh: lemma + '·zh', ...(near ? { near: true } : {}) });
const seg = (i: number, words: string[], borrowed: string[] = []) =>
  ({ i, start: i, end: i + 1, en: '', zh: '', kw: [...words.map((w) => kw(w)), ...borrowed.map((w) => kw(w, true))] });
// own words: 0:a b · 1:c · 2:(none) · 3:d e f · 4:g · 5:h · 6:i j · 7:k
const SEGS = [seg(0, ['a', 'b']), seg(1, ['c'], ['a', 'b']), seg(2, [], ['c', 'd']), seg(3, ['d', 'e', 'f']),
  seg(4, ['g']), seg(5, ['h']), seg(6, ['i', 'j']), seg(7, ['k'])];
const none = new Set<string>();

test('own words first, then nearest segments, earlier first at equal distance', () => {
  assert.deepEqual(keywordsFor(SEGS, 2, none).map((w) => w.lemma), ['c', 'd', 'e', 'f', 'a', 'b']);
  assert.deepEqual(keywordsFor(SEGS, 4, none).map((w) => w.lemma), ['g', 'd', 'e', 'f', 'h', 'i']);
});

test('package near items are ignored: only own words are borrowed, with their home segment', () => {
  const r = keywordsFor(SEGS, 1, none);
  assert.deepEqual(r.map((w) => [w.lemma, w.home, !!w.near]), [['c', 1, false], ['a', 0, true], ['b', 0, true], ['d', 3, true], ['e', 3, true], ['f', 3, true]]);
});

test('known words are skipped and the gap is filled from further away', () => {
  const known = new Set(['d', 'e', 'a']);
  assert.deepEqual(keywordsFor(SEGS, 2, known).map((w) => w.lemma), ['c', 'f', 'b', 'g', 'h', 'i']);
});

test('cap, edges, duplicates and reach', () => {
  assert.equal(keywordsFor(SEGS, 0, none).length, 6);
  assert.deepEqual(keywordsFor(SEGS, 7, none, 6, 1).map((w) => w.lemma), ['k', 'i', 'j']);
  assert.deepEqual(keywordsFor(SEGS, 99, none), []);
  const dup = [seg(0, ['x']), seg(1, ['x', 'y'])];
  assert.deepEqual(keywordsFor(dup, 0, none).map((w) => w.lemma), ['x', 'y']);
});

test('case-insensitive known check; transcript shows own words only', () => {
  assert.deepEqual(ownKeywords(SEGS[1], new Set(['c'])), []);
  assert.deepEqual(ownKeywords(SEGS[2], none), []);
  assert.deepEqual(ownKeywords(SEGS[3], new Set(['e'])).map((w) => w.lemma), ['d', 'f']);
});
