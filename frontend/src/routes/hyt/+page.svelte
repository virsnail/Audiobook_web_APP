<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import { authStore } from '#lib/stores/auth.svelte.ts';
  import { listJobs, retryJob, submitUrl, type HytJob, type HytStorage } from '#lib/hyt/api.ts';

  let url = $state('');
  let submitting = $state(false);
  let error = $state('');
  let jobs = $state<HytJob[]>([]);
  let storage = $state<HytStorage | null>(null);
  let timer: ReturnType<typeof setInterval> | null = null;

  const STATUS: Record<HytJob['status'], { label: string; cls: string }> = {
    queued: { label: 'Queued｜排队中', cls: 'bg-gray-100 text-gray-700' },
    processing: { label: 'Processing｜处理中', cls: 'bg-yellow-100 text-yellow-800' },
    done: { label: 'Ready｜可播放', cls: 'bg-green-100 text-green-800' },
    failed: { label: 'Failed｜失败', cls: 'bg-red-100 text-red-700' },
  };

  const gb = (b: number) => (b / 1024 ** 3).toFixed(1);

  const usedPct = $derived(storage
    ? Math.min(100, 100 * storage.used_bytes / storage.cap_bytes)
    : 0);

  async function refresh() {
    try {
      const r = await listJobs();
      jobs = r.jobs;
      storage = r.storage;
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  }

  async function submit(e: SubmitEvent) {
    e.preventDefault();
    error = '';
    submitting = true;
    try {
      const job = await submitUrl(url.trim());
      url = '';
      if (job.status === 'done') {
        goto(resolve('/hyt/[bookId]', { bookId: job.book_id }));
        return;
      }
      await refresh();
    } catch (err) {
      error = err instanceof Error ? err.message : String(err);
    } finally {
      submitting = false;
    }
  }

  async function retry(job: HytJob) {
    try {
      await retryJob(job.job_id);
      await refresh();
    } catch (err) {
      error = err instanceof Error ? err.message : String(err);
    }
  }

  onMount(() => {
    if (!authStore.isLoggedIn) {
      goto(resolve('login'));
      return;
    }
    refresh();
    // Poll quickly while something is being prepared, slowly otherwise.
    let ticks = 0;
    timer = setInterval(() => {
      const active = jobs.some((j) => j.status === 'queued' || j.status === 'processing');
      if (active || ++ticks % 6 === 0) refresh();
    }, 5000);
  });
  onDestroy(() => timer && clearInterval(timer));
</script>

<!--
  HearYoutube home: paste a YouTube URL, watch the home worker prepare it, open finished videos.
-->
<svelte:head><title>HearYoutube｜双语听力</title></svelte:head>

<div class="max-w-3xl mx-auto px-4 py-6">
  <div class="flex items-center justify-between mb-6">
    <a href={resolve('/')} class="text-blue-600 hover:underline text-sm">← Bookshelf｜书架</a>
    <h1 class="text-2xl font-bold text-gray-800">HearYoutube</h1>
    <span class="w-20"></span>
  </div>

  <p class="text-gray-600 text-sm mb-4">
    Paste a YouTube video link. The home worker downloads it, splits the English captions into
    meaning chunks, adds Chinese translation and key words, then it appears here and on the
    bookshelf under the <b>HearYoutube</b> tag.<br />
    粘贴 YouTube 视频链接。家中工作机会下载视频、按语义切分英文字幕、加上中文翻译和关键词；完成后出现在这里，并在书架的
    <b>HearYoutube</b> 标签下。
  </p>

  <form onsubmit={submit} class="flex gap-2 mb-3">
    <input
      bind:value={url}
      type="url"
      required
      placeholder="https://www.youtube.com/watch?v=…"
      class="flex-1 px-4 py-3 rounded-xl border border-gray-300 focus:outline-none focus:ring-2 focus:ring-red-400"
      aria-label="YouTube URL"
    />
    <button
      type="submit"
      disabled={submitting || !url.trim()}
      class="px-5 py-3 rounded-xl bg-red-500 text-white font-medium hover:bg-red-600 disabled:opacity-50"
    >
      {submitting ? '…' : 'Add｜添加'}
    </button>
  </form>
  {#if error}
    <p class="text-red-600 text-sm mb-3" role="alert">{error}</p>
  {/if}

  {#if storage}
    <div class="mb-6">
      <div class="flex justify-between text-xs text-gray-500 mb-1">
        <span>Storage｜存储 {gb(storage.used_bytes)} / {gb(storage.cap_bytes)} GB</span>
        <span>VPS disk free｜服务器剩余 {gb(storage.disk_free_bytes)} GB</span>
      </div>
      <div class="h-2 bg-gray-200 rounded-full overflow-hidden">
        <div
          class="h-full {usedPct > 90 ? 'bg-red-500' : usedPct > 70 ? 'bg-orange-400' : 'bg-green-500'}"
          style="width: {usedPct}%"
        ></div>
      </div>
    </div>
  {/if}

  <ul class="space-y-3">
    {#each jobs as job (job.job_id)}
      <li class="bg-white rounded-xl border border-gray-100 shadow-sm p-4">
        <div class="flex items-start gap-3">
          <div class="flex-1 min-w-0">
            {#if job.status === 'done'}
              <a href={resolve('/hyt/[bookId]', { bookId: job.book_id })} class="font-medium text-blue-700 hover:underline line-clamp-2">
                {job.title}
              </a>
            {:else}
              <p class="font-medium text-gray-800 line-clamp-2">{job.title}</p>
            {/if}
            <p class="text-xs text-gray-500 mt-1 break-all">{job.url}</p>
            {#if job.status !== 'done' && job.message}
              <p class="text-sm text-gray-600 mt-2">{job.message}</p>
            {/if}
            {#if job.status === 'failed' && job.error}
              <p class="text-xs text-red-600 mt-1 line-clamp-3">{job.error}</p>
            {/if}
          </div>
          <div class="flex flex-col items-end gap-2">
            <span class="text-xs px-2 py-1 rounded-full whitespace-nowrap {STATUS[job.status].cls}">
              {STATUS[job.status].label}
            </span>
            {#if job.status === 'failed'}
              <button onclick={() => retry(job)} class="text-xs text-blue-600 hover:underline">Retry｜重试</button>
            {/if}
          </div>
        </div>
      </li>
    {:else}
      <li class="text-gray-400 text-sm text-center py-8">No videos yet｜还没有视频</li>
    {/each}
  </ul>
</div>
