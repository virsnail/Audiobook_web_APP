<script lang="ts">
  import { onMount, onDestroy, tick as svelteTick } from 'svelte';
  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import { authStore } from '#lib/stores/auth.svelte.ts';
  import { saveProgress, getProgress } from '#lib/utils/api.ts';
  import { getMediaTicket, getPackage, mediaUrl, type HytPackage } from '#lib/hyt/api.ts';
  import { HytDriver, type DriverSnapshot } from '#lib/hyt/driver.ts';
  import { subtitleFor, type PlayState, type Settings, type Source } from '#lib/hyt/engine.ts';
  import { keywordsFor, ownKeywords, type ShownKeyword } from '#lib/hyt/keywords.ts';
  import { listVocab, putVocab, deleteVocab } from '#lib/vocab/api.ts';
  import { SvelteSet } from 'svelte/reactivity';

  type Mode = 'video' | 'audio' | 'listen';
  // Key words under each transcript line: hidden, English only, + Chinese, + Chinese and level.
  type TranscriptKw = 'off' | 'en' | 'en_zh' | 'full';
  const TKW_OPTIONS: [TranscriptKw, string][] = [
    ['off', 'Hidden｜隐藏'], ['en', 'English｜英文'], ['en_zh', 'English + 中文'], ['full', 'English + 中文 + level｜等级'],
  ];
  interface Prefs extends Settings { zhSubs: boolean; mode: Mode; tkw: TranscriptKw }

  const PREFS_KEY = 'hyt_prefs_v1';
  const DEFAULT_PREFS: Prefs = { N: 2, M: 1, x0: 1.0, xch: 1.75, zhSubs: false, mode: 'video', tkw: 'en_zh' };
  const bookId = page.params.bookId as string;
  const POS_KEY = `hyt_pos_${bookId}`;

  let prefs = $state<Prefs>(loadPrefs());
  let pkg = $state<HytPackage | null>(null);
  let ticket = $state('');
  const media = (name: string) => mediaUrl(bookId, name, ticket);
  let loadError = $state('');
  let snap = $state<DriverSnapshot | null>(null);
  let audioEl = $state<HTMLAudioElement | null>(null);
  let audioEl2 = $state<HTMLAudioElement | null>(null);
  let videoEl = $state<HTMLVideoElement | null>(null);
  let showSettings = $state(false);
  // Wide screens: the transcript sits open in the right column; phones: folded under the player.
  let showTranscript = $state(typeof window !== 'undefined' && window.matchMedia('(min-width: 1024px)').matches);
  let driver: HytDriver | null = null;
  let lastServerSave = 0;
  let lastLocalSave = 0;
  let transcriptEl = $state<HTMLElement | null>(null);

  const segs = $derived(pkg?.segments ?? []);
  const k = $derived(snap ? Math.min(snap.state.k, segs.length - 1) : 0);
  const current = $derived(segs[k]);
  // Words the user marked "I know it" (their vocabulary, status known = 初步掌握): never shown as key words.
  const known = new SvelteSet<string>();
  let vocabNote = $state(''); // vocabulary could not be loaded: key words still work, marking does not
  let toast = $state<{ text: string; undo?: () => void } | null>(null);
  let toastTimer: ReturnType<typeof setTimeout> | undefined;
  const shown = $derived(keywordsFor(segs, k, known));
  const sub = $derived(snap && prefs.mode !== 'listen' ? subtitleFor(snap.state, snap.t, segs, prefs.zhSubs) : null);
  const phaseLabel = $derived.by(() => {
    if (!snap) return '';
    const st = snap.state;
    if (st.phase === 'en') return `English｜英文 ${st.rep}/${prefs.N}`;
    if (st.phase === 'zh') return `中文｜Chinese ${st.rep}/${prefs.M}`;
    return 'Normal｜正常播放';
  });
  const enClock = $derived.by(() => {
    if (!snap || !pkg) return 0;
    if (snap.source === 'en') return snap.t;
    return segs[k]?.start ?? 0;
  });

  function loadPrefs(): Prefs {
    try {
      return { ...DEFAULT_PREFS, ...JSON.parse(localStorage.getItem(PREFS_KEY) || '{}') };
    } catch {
      return { ...DEFAULT_PREFS };
    }
  }

  function clamp(v: number, lo: number, hi: number, dflt: number): number {
    return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : dflt;
  }

  function savePrefs() {
    // N 1–10 (English is always heard); M 0–10, 0 = no Chinese audio (author, 2026-12-09).
    prefs.N = Math.round(clamp(Number(prefs.N), 1, 10, 2));
    prefs.M = Math.round(clamp(Number(prefs.M), 0, 10, 1));
    prefs.x0 = Math.round(clamp(Number(prefs.x0), 0.5, 3.5, 1) * 20) / 20;
    prefs.xch = Math.round(clamp(Number(prefs.xch), 0.5, 3.5, 1.75) * 20) / 20;
    if (!TKW_OPTIONS.some(([v]) => v === prefs.tkw)) prefs.tkw = 'en_zh';
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    driver?.setSettings({ N: prefs.N, M: prefs.M, x0: prefs.x0, xch: prefs.xch });
  }

  function fmt(sec: number): string {
    const s = Math.max(0, Math.floor(sec));
    const h = Math.floor(s / 3600);
    const m = Math.floor(s % 3600 / 60);
    const ss = String(s % 60).padStart(2, '0');
    return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
  }

  // ------------------------------------------------------------ position saving

  interface SavedPos { state: PlayState; t: number; source: Source }

  let lastSavedKey = '';

  function persist(s: DriverSnapshot, force = false) {
    const now = Date.now();
    // Save on every phase/segment change and on pause at once; otherwise every 2 s.
    const key = `${s.state.k}|${s.state.phase}|${s.state.rep}|${s.playing}`;
    if (key !== lastSavedKey) {
      lastSavedKey = key;
      force = true;
    }
    if (force || now - lastLocalSave > 2000) {
      lastLocalSave = now;
      const saved: SavedPos = { state: s.state, t: s.t, source: s.source };
      localStorage.setItem(POS_KEY, JSON.stringify(saved));
    }
    if (now - lastServerSave > 20000 || force && !s.playing) {
      lastServerSave = now;
      saveProgress(bookId, {
        current_position: Math.min(360000, driver?.englishTime() ?? 0),
        current_segment: s.state.k,
        playback_speed: prefs.x0,
      }).catch(() => {});
    }
  }

  async function restorePosition(d: HytDriver) {
    const raw = localStorage.getItem(POS_KEY);
    if (raw) {
      try {
        const p: SavedPos = JSON.parse(raw);
        await d.restore(p.state, p.t, p.source);
        return;
      } catch {
        /* fall through to the server copy */
      }
    }
    try {
      const p = await getProgress(bookId);
      if (p && typeof p.current_position === 'number' && p.current_position > 0) {
        await d.seekEnglish(p.current_position);
        return;
      }
    } catch {
      /* no saved progress */
    }
    await d.restore({ k: 0, phase: 'normal', rep: 0 }, 0, 'en');
  }

  // ------------------------------------------------------------ setup

  async function loadKnown() {
    try {
      const { items } = await listVocab();
      for (const it of items) if (it.status === 'known') known.add(it.lemma.toLowerCase());
      vocabNote = '';
    } catch {
      vocabNote = 'Vocabulary not loaded: "I know it" is unavailable｜词汇表未加载，暂时不能标记';
    }
  }

  function showToast(text: string, undo?: () => void) {
    clearTimeout(toastTimer);
    toast = { text, undo };
    toastTimer = setTimeout(() => (toast = null), 6000);
  }

  /** "I know it": the word goes into the vocabulary as 初步掌握 and stops being shown. */
  async function markKnown(w: ShownKeyword) {
    const lemma = w.lemma.toLowerCase();
    known.add(lemma);
    try {
      await putVocab(lemma, {
        pos: w.pos, zh: w.zh, cefr: w.cefr ?? null,
        book_id: /^[0-9a-f]{8}-([0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(bookId) ? bookId : null,
        example: segs[w.home]?.en?.slice(0, 600) ?? null,
      });
      showToast(`“${w.lemma}” → Vocabulary · Initially mastered｜已加入词汇表 · 初步掌握`, () => unmark(lemma));
    } catch (e) {
      known.delete(lemma);
      showToast(`Not saved｜未保存：${e instanceof Error ? e.message : e}`);
    }
  }

  async function unmark(lemma: string) {
    toast = null;
    try {
      await deleteVocab(lemma);
      known.delete(lemma);
    } catch (e) {
      showToast(`Undo failed｜撤销失败：${e instanceof Error ? e.message : e}`);
    }
  }

  async function setup() {
    loadError = '';
    driver?.destroy();
    driver = null;
    try {
      const [p, tk] = await Promise.all([getPackage(bookId, prefs.mode === 'listen'), getMediaTicket(bookId)]);
      ticket = tk.ticket;
      pkg = p;
    } catch (e) {
      loadError = e instanceof Error ? e.message : String(e);
      return;
    }
    await svelteTick(); // let the <audio>/<video> for this mode render
    if (!audioEl || !pkg) return;
    const urls = { en: media(pkg.files.en), zh: media(pkg.files.zh) };
    driver = new HytDriver(
      audioEl2 ? [audioEl, audioEl2] : audioEl,
      prefs.mode === 'video' ? videoEl : null,
      pkg.segments,
      pkg.zh_audio,
      urls,
      { N: prefs.N, M: prefs.M, x0: prefs.x0, xch: prefs.xch },
      (s) => {
        snap = s;
        persist(s);
        updateMediaSession(s);
      },
    );
    await restorePosition(driver);
    setupMediaSession();
  }

  async function switchMode(mode: Mode) {
    if (mode === prefs.mode) return;
    const wasPlaying = snap?.playing;
    if (snap) persist(snap, true);
    prefs.mode = mode;
    savePrefs();
    await setup();
    if (wasPlaying) await driver?.play();
  }

  // ------------------------------------------------------------ media session (lock screen, car buttons)

  function setupMediaSession() {
    if (!('mediaSession' in navigator) || !pkg) return;
    const ms = navigator.mediaSession;
    ms.metadata = new MediaMetadata({
      title: pkg.title,
      artist: pkg.channel || 'HearYoutube',
      album: 'HearYoutube',
      artwork: pkg.files.thumb ? [{ src: media(pkg.files.thumb), sizes: '480x360', type: 'image/jpeg' }] : [],
    });
    ms.setActionHandler('play', () => driver?.play());
    ms.setActionHandler('pause', () => driver?.pause());
    ms.setActionHandler('previoustrack', () => driver?.prev());
    ms.setActionHandler('nexttrack', () => driver?.next());
    try {
      ms.setActionHandler('seekbackward', () => driver?.replay());
      ms.setActionHandler('seekforward', () => driver?.next());
    } catch {
      /* not supported everywhere */
    }
  }

  function updateMediaSession(s: DriverSnapshot) {
    if ('mediaSession' in navigator) navigator.mediaSession.playbackState = s.playing ? 'playing' : 'paused';
  }

  // ------------------------------------------------------------ keyboard

  function onKey(e: KeyboardEvent) {
    const tag = (e.target as HTMLElement)?.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (e.code === 'Space') {
      e.preventDefault();
      driver?.toggle();
    } else if (e.code === 'ArrowLeft') driver?.prev();
    else if (e.code === 'ArrowRight') driver?.next();
    else if (e.key === 'r' || e.key === 'R') driver?.replay();
  }

  $effect(() => {
    // keep the current transcript line in view
    if (!showTranscript || !transcriptEl) return;
    const el = transcriptEl.querySelector(`[data-seg="${k}"]`);
    el?.scrollIntoView({ block: 'nearest' });
  });

  onMount(() => {
    if (!authStore.isLoggedIn) {
      goto(resolve('login'));
      return;
    }
    setup();
    loadKnown();
    const save = () => snap && persist(snap, true);
    window.addEventListener('pagehide', save);
    document.addEventListener('visibilitychange', save);
    return () => {
      window.removeEventListener('pagehide', save);
      document.removeEventListener('visibilitychange', save);
    };
  });

  onDestroy(() => {
    if (snap) persist(snap, true);
    driver?.destroy();
    if ('mediaSession' in navigator) {
      for (const a of ['play', 'pause', 'previoustrack', 'nexttrack', 'seekbackward', 'seekforward'] as const) {
        try {
          navigator.mediaSession.setActionHandler(a, null);
        } catch {
          /* ignore */
        }
      }
    }
  });

  const POS_LABEL: Record<string, string> = {
    verb: 'Verb｜动词', noun: 'Noun｜名词', adj: 'Adjective｜形容词', adv: 'Adverb｜副词', phrase: 'Phrase｜短语',
  };
</script>

<!--
  HearYoutube player: N+M bilingual repetition per semantic segment.
  Logic: #lib/hyt/engine.ts (pure, unit-tested) + #lib/hyt/driver.ts (media elements).
  Modes: video (picture + sound), audio (sound + subtitles + key words, no video download),
         listen (sound only: no subtitles, no key words, timing-only package) for driving.
-->
<svelte:window onkeydown={onKey}></svelte:window>

<svelte:head>
  <title>{pkg?.title ?? 'HearYoutube'}</title>
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
</svelte:head>

<!-- The single audio element carries all sound in every mode. -->
<audio bind:this={audioEl} preload="auto" class="hidden"></audio>
<!-- second track, kept buffered for instant English/Chinese switches (driver.ts) -->
<audio bind:this={audioEl2} preload="auto" class="hidden"></audio>

<div class="w-full px-3 sm:px-4 lg:px-6 py-4">
  <!-- top bar -->
  <div class="flex flex-wrap items-center gap-2 mb-3">
    <a
      href={resolve('/')}
      class="text-blue-600 hover:underline text-sm whitespace-nowrap"
    >← Bookshelf｜书架</a>

    <h1
      class="flex-1 min-w-0 font-semibold text-gray-800 truncate"
      title={pkg?.title}
    >{pkg?.title ?? '…'}</h1>

    <div
      class="flex rounded-xl overflow-hidden border border-gray-200 text-sm"
      role="group"
      aria-label="Mode｜模式"
    >
      {#each [
        ['video', 'Video｜视频'],
        ['audio', 'Audio｜音频'],
        ['listen', 'Listen｜聆听']
      ] as [m, label]}
        <button
          class="px-3 py-1.5 {prefs.mode === m ? 'bg-red-500 text-white' : 'bg-white text-gray-700 hover:bg-gray-50'}"
          aria-pressed={prefs.mode === m}
          onclick={() => switchMode(m as Mode)}>{label}</button
        >
      {/each}
    </div>
  </div>

  {#if loadError}
    <div
      class="p-4 bg-red-50 text-red-700 rounded-xl"
      role="alert"
    >
      {loadError}
      <a class="underline" href={resolve('/')}>← Bookshelf｜书架</a>
    </div>
  {:else if !pkg}
    <p class="text-gray-500 p-8 text-center">Loading｜加载中…</p>
  {:else}
    <!-- Wide screens: the picture fills everything left of one right column (transcript above,
         key words below, same width). Phones: one column. -->
    <div class="flex flex-col gap-4 {prefs.mode !== 'listen' ? 'lg:grid lg:grid-cols-[minmax(0,1fr)_clamp(20rem,28vw,30rem)] lg:items-start' : ''}">
      <!-- main column -->
      <div class="min-w-0">
        {#if prefs.mode === 'video'}
          <div class="relative bg-black rounded-xl overflow-hidden aspect-video">
            <!-- svelte-ignore a11y_media_has_caption (captions are shown below from segments.json) -->
            <video
              bind:this={videoEl}
              src={media(pkg.files.video)}
              poster={pkg.files.thumb ? media(pkg.files.thumb) : undefined}
              muted
              playsinline
              preload="auto"
              class="w-full h-full"
              onclick={() => driver?.toggle()}
            ></video>
          </div>
        {:else if prefs.mode === 'audio' && pkg.files.thumb}
          <img src={media(pkg.files.thumb)} alt="" class="w-full max-h-56 object-cover rounded-xl opacity-90" />
        {/if}

        {#if prefs.mode !== 'listen'}
          <!-- subtitle -->
          <div
            class="mt-3 min-h-[5.5rem] p-4 rounded-xl bg-gray-900 text-white text-lg leading-relaxed whitespace-pre-line"
            lang={sub?.lang === 'zh' ? 'zh-CN' : 'en'}
            aria-live="polite"
          >
            {sub?.text ?? ''}
          </div>
        {/if}

        <!-- status + transport -->
        <div class="mt-3 flex items-center justify-between text-sm text-gray-600">
          <span>Segment｜段 {Math.min(k + 1, segs.length)}/{segs.length}</span>
          <span
            class="px-2 py-0.5 rounded-full {snap?.state.phase === 'zh' ? 'bg-orange-100 text-orange-800' : snap?.state.phase === 'en' ? 'bg-blue-100 text-blue-800' : 'bg-gray-100'}"
            >{phaseLabel}</span
          >
          <span>{fmt(enClock)} / {fmt(pkg.duration)}</span>
        </div>
        <input
          type="range"
          min="0"
          max={pkg.duration}
          step="1"
          value={enClock}
          onchange={(e) => driver?.seekEnglish(Number((e.target as HTMLInputElement).value))}
          class="w-full mt-1 accent-red-500"
          aria-label="Timeline｜进度"
        />
        <div
          class="flex items-center justify-center gap-3 mt-2 {prefs.mode === 'listen' ? 'py-6' : ''}"
        >
          <button
            class="ctl"
            onclick={() => driver?.prev()}
            aria-label="Previous segment｜上一段"
          >⏮</button>

          <button
            class="ctl"
            onclick={() => driver?.replay()}
            aria-label="Replay segment｜重听本段"
          >↺</button>

          <button
            class="ctl play"
            onclick={() => driver?.toggle()}
            aria-label={snap?.playing ? 'Pause｜暂停' : 'Play｜播放'}
          >{snap?.playing ? '⏸' : '▶'}</button>

          <button
            class="ctl"
            onclick={() => driver?.next()}
            aria-label="Next segment｜下一段"
          >⏭</button>

          <button
            class="ctl"
            onclick={() => showSettings = !showSettings}
            aria-label="Settings｜设置"
            aria-expanded={showSettings}
          >⚙</button>
        </div>

        {#if showSettings || prefs.mode === 'listen'}
          <!-- settings -->
          <div class="mt-4 p-4 bg-white rounded-xl border border-gray-100 shadow-sm grid sm:grid-cols-2 gap-4 text-sm">
            <label class="flex items-center justify-between gap-2">
              <span>English repeats N｜英文遍数</span>
              <input type="number" min="1" max="10" step="1" bind:value={prefs.N} onchange={savePrefs} class="w-16 border rounded px-2 py-1" />
            </label>
            <label class="flex items-center justify-between gap-2">
              <span>Chinese repeats M｜中文遍数 <small class="text-gray-500">(0 = no Chinese audio｜不播中文)</small></span>
              <input type="number" min="0" max="10" step="1" bind:value={prefs.M} onchange={savePrefs} class="w-16 border rounded px-2 py-1" />
            </label>
            <label class="block">
              <span>Overall speed X0｜整体倍速 <b>{prefs.x0.toFixed(2)}×</b></span>
              <input type="range" min="0.5" max="3.5" step="0.05" bind:value={prefs.x0} oninput={savePrefs} class="w-full accent-blue-500" />
            </label>
            <label class="block">
              <span>Chinese speed Xch｜中文倍速 <b>{prefs.xch.toFixed(2)}×</b></span>
              <input type="range" min="0.5" max="3.5" step="0.05" bind:value={prefs.xch} oninput={savePrefs} class="w-full accent-orange-500" />
            </label>
            {#if prefs.mode !== 'listen'}
              <label class="flex items-center gap-2 sm:col-span-2">
                <input type="checkbox" bind:checked={prefs.zhSubs} onchange={savePrefs} />
                <span>Chinese subtitles while Chinese audio plays｜中文语音时显示中文字幕（否则显示英文字幕）</span>
              </label>
            {/if}
            <p class="sm:col-span-2 text-xs text-gray-500">
              Chinese audio｜中文语音：{pkg.zh_audio === 'dub' ? 'YouTube dub｜YouTube 中文配音' : 'Generated TTS｜合成语音'} ·
              Keys｜快捷键：Space ▶/⏸ · ← → segment · R replay
            </p>
          </div>
        {/if}

      </div>

      {#if prefs.mode !== 'listen'}
        <aside class="min-w-0 flex flex-col gap-4 lg:sticky lg:top-4" aria-label="Transcript and key words｜全文与关键词">
          <section class="bg-white rounded-xl border border-gray-100 shadow-sm">
            <div class="flex flex-wrap items-center gap-x-2 gap-y-1 px-4 py-2">
              <button
                class="flex-1 text-left py-1 text-sm font-semibold text-blue-600 hover:underline whitespace-nowrap"
                onclick={() => showTranscript = !showTranscript}
                aria-expanded={showTranscript}
              >
                {showTranscript ? '▾' : '▸'} Transcript｜全文 ({segs.length})
              </button>
              {#if showTranscript}
                <label class="text-xs text-gray-500 flex items-center gap-1 min-w-0">
                  <span class="whitespace-nowrap">Key words｜关键词</span>
                  <select bind:value={prefs.tkw} onchange={savePrefs} class="border rounded px-1 py-0.5 text-xs max-w-[11rem] min-w-0" aria-label="Key words in the transcript｜全文中的关键词">
                    {#each TKW_OPTIONS as [v, label] (v)}
                      <option value={v}>{label}</option>
                    {/each}
                  </select>
                </label>
              {/if}
            </div>
            {#if showTranscript}
              <ol bind:this={transcriptEl} class="max-h-[45vh] overflow-y-auto border-t border-gray-100 divide-y">
                {#each segs as s (s.i)}
                  <li data-seg={s.i}>
                    <button
                      class="w-full text-left p-3 hover:bg-gray-50 {s.i === k ? 'bg-yellow-50' : ''}"
                      onclick={() => driver?.jump(s.i)}
                    >
                      <span class="text-xs text-gray-400 mr-2">{fmt(s.start)}</span>
                      <span class="text-gray-800 text-sm">{s.en}</span>
                      <span class="block text-gray-500 text-xs mt-1">{s.zh}</span>
                      {#if prefs.tkw !== 'off'}
                        {@const words = ownKeywords(s, known)}
                        {#if words.length}
                          <span class="flex flex-wrap gap-1 mt-1.5">
                            {#each words as w (w.lemma)}
                              <span class="text-xs px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-800">
                                {w.lemma}{#if prefs.tkw !== 'en'}<span class="ml-1 text-indigo-500">{w.zh}</span>{/if}{#if prefs.tkw === 'full' && w.cefr}<span class="ml-1 text-indigo-400">{w.cefr}</span>{/if}
                              </span>
                            {/each}
                          </span>
                        {/if}
                      {/if}
                    </button>
                  </li>
                {/each}
              </ol>
            {/if}
          </section>

          <!-- key words: segment k = the one playing now, or the next one once the previous ended -->
          <section class="bg-white rounded-xl border border-gray-100 shadow-sm p-4" aria-label="Key words｜关键词">
            <h2 class="text-sm font-semibold text-gray-500 mb-3">Key words｜关键词 · #{k + 1}</h2>
            {#if vocabNote}<p class="text-xs text-amber-700 mb-2">{vocabNote}</p>{/if}
            {#if shown.length}
              <ul class="grid grid-cols-2 gap-x-4 gap-y-3">
                {#each shown as w (w.lemma)}
                  <li class="min-w-0 {w.near ? 'opacity-60 hover:opacity-100' : ''}">
                    <span class="text-xs text-gray-400">{POS_LABEL[w.pos] ?? w.pos}{#if w.cefr} · {w.cefr}{/if}{#if w.near} · nearby｜邻近{/if}</span>
                    <p class="text-lg font-semibold text-gray-900 break-words">{w.lemma}</p>
                    {#if w.word.toLowerCase() !== w.lemma}
                      <p class="text-xs text-gray-500 break-words">as spoken｜原文: {w.word}</p>
                    {/if}
                    <p class="text-gray-700 text-sm break-words">{w.zh}</p>
                    {#if !vocabNote}
                      <button
                        class="mt-1 text-xs px-2 py-0.5 rounded-full border border-green-300 text-green-700 hover:bg-green-50"
                        onclick={() => markKnown(w)}
                        title="Hide this word from now on and add it to your vocabulary｜以后不再显示，加入词汇表「初步掌握」"
                        aria-label={`I know “${w.lemma}”｜我会了`}
                      >✓ I know it｜我会了</button>
                    {/if}
                  </li>
                {/each}
              </ul>
            {:else}
              <p class="text-gray-400 text-sm">—</p>
            {/if}
            {#if toast}
              <div class="mt-3 flex items-center gap-2 text-xs bg-gray-900 text-white rounded-lg px-3 py-2" role="status">
                <span class="flex-1">{toast.text}</span>
                {#if toast.undo}<button class="underline" onclick={toast.undo}>Undo｜撤销</button>{/if}
              </div>
            {/if}
          </section>
        </aside>
      {/if}
    </div>
  {/if}
</div>

<style>
  .ctl {
    width: 3rem;
    height: 3rem;
    border-radius: 9999px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 1.25rem;
    background: white;
    border: 1px solid rgb(229 231 235);
  }
  .ctl.play {
    width: 4rem;
    height: 4rem;
    font-size: 1.75rem;
    background: rgb(239 68 68);
    border-color: rgb(239 68 68);
    color: white;
  }
  .ctl.play:hover {
    background: rgb(220 38 38);
  }
  .ctl:focus-visible {
    outline: 3px solid rgb(248 113 113);
    outline-offset: 2px;
  }
</style>
