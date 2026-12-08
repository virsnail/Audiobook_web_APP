/** HearYoutube API client (backend router: backend/app/routers/hyt.py). */
import { authStore } from '$lib/stores/auth.svelte.ts';
import type { Segment } from './engine';

const API = '/api/hyt';

export interface HytJob {
  job_id: string;
  book_id: string;
  video_id: string;
  url: string;
  title: string;
  status: 'queued' | 'processing' | 'done' | 'failed';
  stage: string | null;
  message: string | null;
  error: string | null;
  attempts: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface HytStorage {
  used_bytes: number;
  cap_bytes: number;
  disk_free_bytes: number;
  min_disk_free_bytes: number;
}

export interface HytPackage {
  schema: number;
  book_id: string;
  video_id: string;
  source_url: string;
  title: string;
  channel: string;
  duration: number;
  zh_audio: 'dub' | 'tts';
  translator: string;
  files: { video: string; en: string; zh: string; thumb: string | null };
  segments: Segment[];
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...authStore.getAuthHeader(), ...(init.headers || {}) },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    const e = new Error(typeof err.detail === 'string' ? err.detail : `HTTP ${res.status}`) as Error & { status?: number };
    e.status = res.status;
    throw e;
  }
  return res.json() as Promise<T>;
}

export const submitUrl = (url: string) => call<HytJob>('/jobs', { method: 'POST', body: JSON.stringify({ url }) });
export const listJobs = () => call<{ jobs: HytJob[]; storage: HytStorage }>('/jobs');
export const retryJob = (jobId: string) => call<HytJob>(`/jobs/${jobId}/retry`, { method: 'POST' });
export const getPackage = (bookId: string, lite: boolean) =>
  call<HytPackage>(`/${bookId}/package${lite ? '?lite=true' : ''}`);

/** Short-lived (24 h) ticket for one book: media elements cannot send headers, and the login JWT
 *  must not appear in URLs. */
export const getMediaTicket = (bookId: string) => call<{ ticket: string; expires: number }>(`/${bookId}/media-ticket`);

/** Media URL usable by <audio>/<video>, authorised by a ticket from getMediaTicket. */
export function mediaUrl(bookId: string, name: string, ticket: string): string {
  return `${API}/${bookId}/media/${encodeURIComponent(name)}?t=${encodeURIComponent(ticket)}`;
}
