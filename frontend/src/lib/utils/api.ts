/**
 * API 工具函数
 */

import { authStore } from '$lib/stores/auth.svelte.ts';
import { browser } from '$app/environment';

const API_BASE = '/api';

// 通用请求函数
async function request<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...authStore.getAuthHeader(),
    ...(options.headers as Record<string, string> || {})
  };
  
  // 如果是 FormData，不设置 Content-Type（让浏览器自动设置）
  if (options.body instanceof FormData) {
    delete headers['Content-Type'];
  }
  
  const response = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers,
  });
  
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: '请求失败' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  
  // 处理空响应
  const text = await response.text();
  if (!text) return {} as T;
  
  return JSON.parse(text);
}

// ============ 认证 API ============

export interface LoginResponse {
  access_token: string;
}

export interface UserResponse {
  id: string;
  email: string;
  nickname: string;
  is_admin: boolean;
}

// 发送邮箱验证码
export async function sendEmailCode(email: string): Promise<{ message: string }> {
  return request('/auth/send-code', {
    method: 'POST',
    body: JSON.stringify({ email }),
  });
}

// 用户注册
export async function register(data: {
  email: string;
  password: string;
  nickname?: string;
  invitation_code: string;
  email_code: string;
}): Promise<LoginResponse> {
  return request('/auth/register', {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

// 用户登录
export async function login(email: string, password: string): Promise<LoginResponse> {
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
}

// 获取当前用户信息
export async function getMe(): Promise<UserResponse> {
  return request('/auth/me');
}

// 生成邀请码（管理员）
export async function createInvitationCodes(count: number = 1): Promise<{ codes: string[] }> {
  return request(`/auth/invitation-codes?count=${count}`, {
    method: 'POST',
  });
}

// 忘记密码（找回密码，无需登录）
export async function forgotPassword(email: string, emailCode: string, newPassword: string): Promise<{ message: string }> {
  return request('/auth/forgot-password', {
    method: 'POST',
    body: JSON.stringify({ email, email_code: emailCode, new_password: newPassword }),
  });
}

// 修改密码
export async function changePassword(newPassword: string, emailCode: string): Promise<{ message: string }> {
  return request('/auth/change-password', {
    method: 'PUT',
    body: JSON.stringify({ 
      new_password: newPassword,
      email_code: emailCode
    }),
  });
}

// 退出登录
export async function logout(): Promise<{ message: string }> {
  return request('/auth/logout', {
    method: 'POST',
  });
}

// 记录前端活动
export async function logActivity(action: string, details?: Record<string, any>): Promise<void> {
  // 不等待日志记录结果，避免阻塞 UI
  request('/activity/log', {
    method: 'POST',
    body: JSON.stringify({ action, details }),
  }).catch(e => console.error('Log activity failed', e));
}


// ============ 书籍 API ============

export interface BookTagInfo {
  id: string;
  name: string;
  owner_id: string;
}

export interface Book {
  id: string;
  owner_id: string;
  title: string;
  author?: string;
  description?: string;
  cover_path?: string;
  total_duration?: number;
  total_segments?: number;
  is_public: boolean;
  book_type?: string; // "txt" | "epub" | "hyt" (HearYoutube)
  epub_structure?: string; // JSON for EPUB metadata
  processing_status?: string; // "ready" | "processing" | "failed"
  processing_error?: string;
  created_at: string;
  tags: BookTagInfo[];
}

export interface BookListResponse {
  books: Book[];
  total: number;
}

export interface ChapterMeta {
  id: string;
  duration: number;
}

export interface BookManifest {
  chapters: ChapterMeta[];
  totalDuration: number;
}

// 获取书籍列表（支持标签筛选和排序）
export async function getBooks(options?: {
  tag_ids?: string[];
  sort_by?: string;
}): Promise<BookListResponse> {
  const params = new URLSearchParams();
  if (options?.tag_ids && options.tag_ids.length > 0) {
    params.set('tag_ids', options.tag_ids.join(','));
  }
  if (options?.sort_by) {
    params.set('sort_by', options.sort_by);
  }
  const qs = params.toString();
  return request(`/books${qs ? '?' + qs : ''}`);
}

// 上传书籍
export async function uploadBook(formData: FormData): Promise<Book> {
  return request('/books', {
    method: 'POST',
    body: formData,
  });
}

// 从文本创建有声书 (TTS 转换)
export async function uploadTxtBook(formData: FormData): Promise<Book> {
  return request('/books/from-text', {
    method: 'POST',
    body: formData,
  });
}

// 获取书籍详情
export async function getBook(bookId: string): Promise<Book> {
  return request(`/books/${bookId}`);
}

// 获取书籍章节清单
export async function getBookManifest(bookId: string): Promise<BookManifest> {
  return request(`/books/${bookId}/manifest`);
}

// 获取章节文本
export async function getChapterText(bookId: string, chapterId: string): Promise<string> {
  const response = await fetch(`${API_BASE}/books/${bookId}/chapters/${chapterId}/text`, {
    headers: authStore.getAuthHeader(),
  });
  if (!response.ok) throw new Error('获取章节文本失败');
  return response.text();
}

// 获取章节对齐数据
export async function getChapterAlignment(bookId: string, chapterId: string): Promise<any> {
  return request(`/books/${bookId}/chapters/${chapterId}/alignment`);
}

// 修改书籍（如书名，仅所有者）
export async function updateBook(bookId: string, data: { title: string }): Promise<Book> {
  return request(`/books/${bookId}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  });
}

// 删除书籍
export async function deleteBook(bookId: string): Promise<{ message: string }> {
  return request(`/books/${bookId}`, {
    method: 'DELETE',
  });
}

// 分享书籍
export async function shareBook(
  bookId: string, 
  email?: string
): Promise<{ message: string }> {
  const url = email 
    ? `/books/${bookId}/share?shared_to_email=${encodeURIComponent(email)}`
    : `/books/${bookId}/share`;
  return request(url, {
    method: 'POST',
  });
}

// 获取书籍分享状态
export async function getBookShares(
  bookId: string
): Promise<{
  is_public: boolean;
  shared_users: Array<{
    email: string;
    nickname: string;
    shared_at: string | null;
  }>;
  total_shares: number;
}> {
  return request(`/books/${bookId}/shares`, {
    method: 'GET',
  });
}

// 取消所有分享
export async function unshareBook(
  bookId: string
): Promise<{ message: string; deleted_shares: number }> {
  return request(`/books/${bookId}/shares`, {
    method: 'DELETE',
  });
}

// 保存阅读进度
export async function saveProgress(
  bookId: string,
  data: {
    current_position: number;
    current_segment: number;
    playback_speed: number;
  }
): Promise<any> {
  return request(`/books/${bookId}/progress`, {
    method: 'PUT',
    body: JSON.stringify(data),
  });
}

// 获取阅读进度
export async function getProgress(bookId: string): Promise<any> {
  return request(`/books/${bookId}/progress`);
}

// ============ 书签 API ============

export interface BookmarkItem {
  id: string;
  book_id: string;
  segment_index: number;
  snippet: string | null;
  created_at: string;
}

// 获取本书书签列表
export async function getBookmarks(bookId: string): Promise<BookmarkItem[]> {
  return request(`/books/${bookId}/bookmarks`);
}

// 添加书签
export async function createBookmark(
  bookId: string,
  data: { segment_index: number; snippet?: string }
): Promise<BookmarkItem> {
  return request(`/books/${bookId}/bookmarks`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

// 删除书签
export async function deleteBookmark(bookId: string, bookmarkId: string): Promise<void> {
  await request(`/books/${bookId}/bookmarks/${bookmarkId}`, {
    method: 'DELETE',
  });
}

// ============ 标签 API ============

export interface Tag {
  id: string;
  name: string;
  owner_id: string;
  book_count: number;
  created_at: string;
}

// 获取当前用户的所有标签
export async function getTags(): Promise<Tag[]> {
  return request('/tags');
}

// 创建新标签
export async function createTag(name: string): Promise<Tag> {
  return request('/tags', {
    method: 'POST',
    body: JSON.stringify({ name }),
  });
}

// 修改标签名称
export async function updateTag(tagId: string, name: string): Promise<Tag> {
  return request(`/tags/${tagId}`, {
    method: 'PATCH',
    body: JSON.stringify({ name }),
  });
}

// 删除标签
export async function deleteTag(tagId: string): Promise<void> {
  await request(`/tags/${tagId}`, {
    method: 'DELETE',
  });
}

// 搜索标签
export async function searchTags(query: string): Promise<Tag[]> {
  return request(`/tags/search?q=${encodeURIComponent(query)}`);
}

// 更新书籍的标签（全量替换）
export async function updateBookTags(bookId: string, tagIds: string[]): Promise<Tag[]> {
  return request(`/books/${bookId}/tags`, {
    method: 'PUT',
    body: JSON.stringify({ tag_ids: tagIds }),
  });
}

// 获取书籍的标签
export async function getBookTags(bookId: string): Promise<Tag[]> {
  return request(`/books/${bookId}/tags`);
}
