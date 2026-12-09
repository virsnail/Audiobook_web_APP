<script lang="ts">
  // Personal vocabulary (K-06): words marked "I know it" in the HearYoutube key-word panel.
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import { authStore } from '#lib/stores/auth.svelte.ts';
  import { listVocab, deleteVocab, STATUS_LABEL, type VocabEntry } from '#lib/vocab/api.ts';

  type Sort = 'new' | 'az' | 'level';
  let items = $state<VocabEntry[]>([]);
  let loading = $state(true);
  let error = $state('');
  let q = $state('');
  let sort = $state<Sort>('new');
  let busy = $state<string | null>(null);

  const LEVELS = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'];
  const POS: Record<string, string> = { verb: '动词', noun: '名词', adj: '形容词', adv: '副词', phrase: '短语' };

  const shown = $derived.by(() => {
    const needle = q.trim().toLowerCase();
    const list = items.filter((i) => !needle || i.lemma.includes(needle) || (i.zh ?? '').includes(needle));
    if (sort === 'az') return [...list].sort((a, b) => a.lemma.localeCompare(b.lemma));
    if (sort === 'level') return [...list].sort((a, b) => LEVELS.indexOf(b.cefr ?? '') - LEVELS.indexOf(a.cefr ?? '') || a.lemma.localeCompare(b.lemma));
    return list; // the API returns newest first
  });

  async function load() {
    loading = true;
    try {
      items = (await listVocab()).items;
      error = '';
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      loading = false;
    }
  }

  /** Back to learning: the word is removed from the list and shows as a key word again. */
  async function remove(lemma: string) {
    busy = lemma;
    try {
      await deleteVocab(lemma);
      items = items.filter((i) => i.lemma !== lemma);
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = null;
    }
  }

  const day = (iso: string | null) => (iso ? iso.slice(0, 10) : '');

  onMount(() => {
    if (!authStore.isLoggedIn) {
      goto(resolve('login'));
      return;
    }
    load();
  });
</script>

<svelte:head><title>Vocabulary｜词汇表</title></svelte:head>

<div class="max-w-4xl mx-auto px-3 sm:px-4 py-4">
  <div class="flex flex-wrap items-center gap-3 mb-4">
    <a href={resolve('/')} class="text-blue-600 hover:underline text-sm">← Bookshelf｜书架</a>
    <h1 class="flex-1 text-xl font-semibold text-gray-800">Vocabulary｜词汇表</h1>
    <span class="text-sm px-2 py-0.5 rounded-full bg-green-100 text-green-800">{STATUS_LABEL.known} · {items.length}</span>
  </div>

  <p class="text-sm text-gray-500 mb-4">
    Words you marked “I know it” in HearYoutube. They are no longer shown as key words; “Back to learning” shows them again.｜在 HearYoutube 里点过“我会了”的词，不再作为关键词出现；点“重新学习”可以让它再出现。
  </p>

  <div class="flex flex-wrap gap-2 mb-3">
    <input bind:value={q} placeholder="Search｜搜索（英文或中文）" class="flex-1 min-w-[12rem] border rounded-lg px-3 py-1.5 text-sm" aria-label="Search｜搜索" />
    <select bind:value={sort} class="border rounded-lg px-2 py-1.5 text-sm" aria-label="Sort｜排序">
      <option value="new">Newest｜最新</option>
      <option value="az">A–Z｜字母</option>
      <option value="level">Level｜难度</option>
    </select>
  </div>

  {#if error}<p class="p-3 mb-3 bg-red-50 text-red-700 rounded-lg text-sm" role="alert">{error}</p>{/if}

  {#if loading}
    <p class="text-gray-500 p-8 text-center">Loading｜加载中…</p>
  {:else if !items.length}
    <p class="text-gray-500 p-8 text-center">No words yet. Tap “✓ I know it｜我会了” next to a key word while watching.｜还没有单词：看视频时在关键词旁点“✓ 我会了”。</p>
  {:else}
    <ul class="bg-white rounded-xl border border-gray-100 divide-y">
      {#each shown as w (w.lemma)}
        <li class="p-3 flex gap-3 items-start">
          <div class="flex-1 min-w-0">
            <p>
              <span class="text-lg font-semibold text-gray-900">{w.lemma}</span>
              <span class="ml-2 text-gray-700">{w.zh ?? ''}</span>
            </p>
            <p class="text-xs text-gray-400 mt-0.5">
              {POS[w.pos ?? ''] ?? w.pos ?? ''}{#if w.cefr} · {w.cefr}{/if} · {day(w.updated_at)}
              {#if w.book_id && w.book_title}
                · <a class="text-blue-500 hover:underline" href={resolve('/hyt/[bookId]', { bookId: w.book_id })}>{w.book_title}</a>
              {/if}
            </p>
            {#if w.example}<p class="text-sm text-gray-500 mt-1 italic break-words">{w.example}</p>{/if}
          </div>
          <button
            class="shrink-0 text-xs px-2 py-1 rounded-full border border-gray-300 text-gray-600 hover:bg-gray-50 disabled:opacity-50"
            disabled={busy === w.lemma}
            onclick={() => remove(w.lemma)}
            title="Remove from the list; it will be shown as a key word again｜移出词汇表，关键词里会重新出现"
          >↺ Back to learning｜重新学习</button>
        </li>
      {/each}
    </ul>
  {/if}
</div>
