/** Personal vocabulary API client (backend router: backend/app/routers/vocab.py, K-06). */
import { authStore } from '#lib/stores/auth.svelte.ts';

const API = '/api/vocab';

export type VocabStatus = 'known'; // 初步掌握
export const STATUS_LABEL: Record<VocabStatus, string> = { known: 'Initially mastered｜初步掌握' };

export interface VocabEntry {
  lemma: string;
  pos: string | null;
  zh: string | null;
  cefr: string | null;
  status: VocabStatus;
  book_id: string | null;
  book_title: string | null;
  example: string | null;
  created_at: string | null;
  updated_at: string | null;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...authStore.getAuthHeader(), ...(init.headers || {}) },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new Error(typeof err.detail === 'string' ? err.detail : `HTTP ${res.status}`);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const listVocab = () => call<{ items: VocabEntry[]; counts: Record<string, number> }>('');
export const putVocab = (lemma: string, body: Partial<Omit<VocabEntry, 'lemma' | 'book_title'>>) =>
  call<VocabEntry>(`/${encodeURIComponent(lemma)}`, { method: 'PUT', body: JSON.stringify({ status: 'known', ...body }) });
export const deleteVocab = (lemma: string) => call<void>(`/${encodeURIComponent(lemma)}`, { method: 'DELETE' });
