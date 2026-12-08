/**
 * 认证状态管理
 * 使用 Svelte 5 runes
 */

import { browser } from '$app/environment';

// Token 存储键
const TOKEN_KEY = 'audiobook_token';
const USER_KEY = 'audiobook_user';
const TICKET_KEY = 'audiobook_media_ticket';
// Renew the media ticket when less than this is left (tickets live 24 h). Renewing changes media
// URLs, so it happens on page load, never in the middle of playback.
const TICKET_RENEW_MS = 12 * 3600 * 1000;

// 用户信息类型
export interface User {
  id: string;
  email: string;
  nickname: string;
  is_admin: boolean;
}

// 状态
let token = $state<string | null>(null);
let user = $state<User | null>(null);
let isLoading = $state(true);
// Short-lived media ticket: media URLs carry this instead of the login token (which must not
// appear in URLs: logs, history, Referer).
let mediaTicket = $state<{ ticket: string; expires: number } | null>(null);
let ticketRequest: Promise<void> | null = null;

// 初始化：从 localStorage 恢复状态
function init() {
  if (browser) {
    const savedToken = localStorage.getItem(TOKEN_KEY);
    const savedUser = localStorage.getItem(USER_KEY);
    
    if (savedToken) {
      token = savedToken;
    }
    try {
      const t = JSON.parse(localStorage.getItem(TICKET_KEY) || 'null');
      if (t && typeof t.ticket === 'string' && t.expires * 1000 > Date.now()) mediaTicket = t;
    } catch {
      /* ignore a damaged entry */
    }
    if (savedUser) {
      try {
        user = JSON.parse(savedUser);
      } catch {
        user = null;
      }
    }
    isLoading = false;
  }
}

// 登录
function login(accessToken: string, userData: User) {
  token = accessToken;
  user = userData;
  
  if (browser) {
    localStorage.setItem(TOKEN_KEY, accessToken);
    localStorage.setItem(USER_KEY, JSON.stringify(userData));
  }
  mediaTicket = null;
  void ensureMediaTicket();
}

/** Fetch a media ticket if there is none or it runs out within TICKET_RENEW_MS. */
function ensureMediaTicket(): Promise<void> {
  if (!browser || !token) return Promise.resolve();
  if (mediaTicket && mediaTicket.expires * 1000 - Date.now() > TICKET_RENEW_MS) return Promise.resolve();
  ticketRequest ??= fetch('/api/auth/media-ticket', { headers: getAuthHeader() })
    .then(async (r) => {
      if (!r.ok) return;
      const t = await r.json();
      mediaTicket = { ticket: t.ticket, expires: t.expires };
      localStorage.setItem(TICKET_KEY, JSON.stringify(mediaTicket));
    })
    .catch(() => {})
    .finally(() => {
      ticketRequest = null;
    });
  return ticketRequest;
}

/** `url` plus the media ticket, or '' while there is no ticket yet (the caller simply waits). */
function mediaUrl(url: string): string {
  if (!url || !mediaTicket) return '';
  return `${url}${url.includes('?') ? '&' : '?'}t=${encodeURIComponent(mediaTicket.ticket)}`;
}

// 登出
function logout() {
  token = null;
  user = null;
  mediaTicket = null;
  
  if (browser) {
    localStorage.removeItem(TICKET_KEY);
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  }
}

// 更新用户信息
function updateUser(userData: User) {
  user = userData;
  
  if (browser) {
    localStorage.setItem(USER_KEY, JSON.stringify(userData));
  }
}

// 获取 Authorization header
function getAuthHeader(): Record<string, string> {
  if (token) {
    return { Authorization: `Bearer ${token}` };
  }
  return {};
}

// 初始化
init();
void ensureMediaTicket();

// 导出 store
export const authStore = {
  // 状态
  get token() { return token; },
  get user() { return user; },
  get isLoading() { return isLoading; },
  get isLoggedIn() { return !!token && !!user; },
  get mediaTicket() { return mediaTicket?.ticket ?? null; },
  
  // 方法
  login,
  logout,
  updateUser,
  getAuthHeader,
  init,
  ensureMediaTicket,
  mediaUrl,
};
