// NOTE: This file centralizes HTTP behavior (cookies, CSRF, timeouts, parsing).
type ApiRequestInit = Omit<RequestInit, 'headers'> & {
  headers?: Record<string, string>;
  timeoutMs?: number;
};

const BASE_URL = '/api';

/**
 * 后端地址前缀：默认与前端同源（空串），跨域部署时用 VITE_API_URL 覆盖。
 * 去掉末尾斜杠，避免拼出 `//api`。
 */
export function getApiBaseUrl(): string {
  const configured = (import.meta.env.VITE_API_URL || '').trim();
  return configured.replace(/\/+$/, '');
}

/** 拼出完整 API 地址；path 以 / 开头且不含 /api 前缀。 */
export function apiUrl(path: string): string {
  return `${getApiBaseUrl()}${BASE_URL}${path}`;
}

/** 统一判断「用户主动中断」：兼容原生 AbortError 与 request() 归一化后的对象。 */
export function isAbortError(err: any): boolean {
  return !!err && (err.name === 'AbortError' || err.code === 499 || err.aborted === true);
}

function getFullUrl(path: string): string {
  return apiUrl(path);
}
const REQUEST_TIMEOUT = 30000;
let csrfToken: string | null = null;

export function clearAuth() {
  localStorage.removeItem('user');
  csrfToken = null;
}

/** 供 SSE 等自定义 fetch 场景复用后端地址与 CSRF 逻辑。 */
export function getApiUrl(path: string): string {
  return getFullUrl(path);
}

export async function ensureCsrfToken(): Promise<string | null> {
  const cookieName = (import.meta as any)?.env?.VITE_CSRF_COOKIE_NAME || 'csrf_token';
  const cookieToken = getCookieValue(cookieName);
  if (cookieToken) {
    csrfToken = cookieToken;
    return cookieToken;
  }
  return csrfToken || await fetchCsrfToken();
}

function getCookieValue(name: string): string | null {
  try {
    const cookies = (typeof document !== 'undefined' && document.cookie) ? document.cookie.split(';') : [];
    for (const c of cookies) {
      const [k, ...rest] = c.trim().split('=');
      if (k === name) {
        return decodeURIComponent(rest.join('='));
      }
    }
    return null;
  } catch {
    return null;
  }
}

async function fetchCsrfToken(): Promise<string | null> {
  try {
    const res = await fetch(getFullUrl('/auth/csrf'), {
      method: 'GET',
      credentials: 'include',
    });
    if (!res.ok) return null;
    const data = await res.json();
    const token = (data && (data.csrfToken as string)) || null;
    csrfToken = token;
    return token;
  } catch {
    return null;
  }
}

async function handleResponse<T>(response: Response): Promise<T> {
  const contentType = response.headers.get('content-type');
  
  if (contentType && contentType.includes('application/json')) {
    return await response.json();
  }
  
  const text = await response.text();
  const lowerText = text.toLowerCase();
  if (lowerText.includes('<!doctype') || lowerText.includes('<html')) {
    return {
      code: response.status,
      error: '服务器返回了HTML页面',
      message: '请求处理失败',
      success: false
    } as T;
  }
  
  try {
    return JSON.parse(text);
  } catch {
    return {
      code: response.status,
      // 5xx 且响应体非 JSON 通常为代理/后端重启的瞬时错误，给出更明确的提示
      error: response.status >= 500 ? '后端服务暂不可用，请稍后重试' : '响应解析失败',
      message: text.substring(0, 200),
      success: false
    } as T;
  }
}

async function request<T>(url: string, options: ApiRequestInit = {}): Promise<T> {
  const { timeoutMs, ...fetchOptions } = options;
  const headers: Record<string, string> = {
    ...options.headers as Record<string, string>,
  };

  const method = (options.method || 'GET').toUpperCase();
  const hasBody = typeof options.body !== 'undefined' && options.body !== null;
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const isBinary = typeof Blob !== 'undefined' && options.body instanceof Blob;

  if (hasBody && !isFormData && !isBinary && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs ?? REQUEST_TIMEOUT);

  try {
    // CSRF for unsafe methods (cookie auth)
    if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
      // Prefer cookie value to avoid stale in-memory token mismatching the latest cookie.
      const cookieName = (import.meta as any)?.env?.VITE_CSRF_COOKIE_NAME || 'csrf_token';
      const cookieToken = getCookieValue(cookieName);
      const token = cookieToken || csrfToken || await fetchCsrfToken();
      if (token) headers['X-CSRF-Token'] = token;
      csrfToken = token;
    }

    const fullUrl = getFullUrl(url);
    console.log(`[API] ${method} ${fullUrl}`);
    const response = await fetch(fullUrl, {
      ...fetchOptions,
      headers,
      signal: controller.signal,
      credentials: 'include',
    });

    clearTimeout(timeoutId);

    const data = await handleResponse(response);

    if (!response.ok) {
      console.error(`[API] 请求失败 ${response.status}:`, data);
      // 部分 4xx/5xx 响应体无 code 字段（如 token 过期返回 {error:'Token已过期'}），
      // 补齐 HTTP 状态码，供调用方按 err.code === 401 等判断错误类型（App 启动重试依赖此判断）
      const err = (data && typeof data === 'object' && !('code' in data))
        ? { ...data, code: response.status }
        : data;
      throw err;
    }

    console.log('[API] 请求成功:', url);
    return data as T;
  } catch (err: any) {
    clearTimeout(timeoutId);
    if (err?.name === 'AbortError' || err?.code === 20) {
      console.warn('[API] 请求被中断:', url);
      // 保留 name='AbortError'，让调用方既能用 err.aborted / code===499，
      // 也能沿用 err.name === 'AbortError' 的既有判断（此前丢失 name 导致误报失败）
      throw { name: 'AbortError', code: 499, error: '请求被中断', aborted: true };
    }
    throw err;
  }
}

export const api = {
  get: <T>(url: string) => request<T>(url),
  post: <T>(url: string, body?: any, options: ApiRequestInit = {}) => request<T>(url, {
    method: 'POST',
    body: (body instanceof FormData || body instanceof Blob || typeof body === 'string')
      ? body
      : JSON.stringify(body),
    ...options,
  }),
  put: <T>(url: string, body?: any, options: ApiRequestInit = {}) => request<T>(url, {
    method: 'PUT',
    body: (body instanceof FormData || body instanceof Blob || typeof body === 'string')
      ? body
      : JSON.stringify(body),
    ...options,
  }),
  delete: <T>(url: string, options: ApiRequestInit = {}) => request<T>(url, { method: 'DELETE', ...options }),
};

export default api;
