// NOTE: This file centralizes HTTP behavior (cookies, CSRF, timeouts, parsing).
type ApiRequestInit = Omit<RequestInit, 'headers'> & {
  headers?: Record<string, string>;
  timeoutMs?: number;
};

const BASE_URL = '/api';

function getFullUrl(path: string): string {
  if (import.meta.env.DEV) {
    return `${BASE_URL}${path}`;
  }
  return `${import.meta.env.VITE_API_URL || 'http://localhost:5000'}${path}`;
}
const REQUEST_TIMEOUT = 30000;
let csrfToken: string | null = null;

export function clearAuth() {
  localStorage.removeItem('user');
  csrfToken = null;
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
    // #region agent log
    fetch('http://127.0.0.1:7477/ingest/35d9631c-f20d-4a6f-b8f5-3cb1894ce70e',{method:'POST',headers:{'Content-Type':'application/json','X-Debug-Session-Id':'729d2b'},body:JSON.stringify({sessionId:'729d2b',runId:'login-debug-1',hypothesisId:'H2',location:'api.ts:fetchCsrfToken',message:'csrf fetch completed',data:{ok:res.ok,status:res.status},timestamp:Date.now()})}).catch(()=>{})
    // #endregion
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
  if (text.includes('<!doctype') || text.includes('<html')) {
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
      error: '响应解析失败',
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
    // #region agent log
    fetch('http://127.0.0.1:7477/ingest/35d9631c-f20d-4a6f-b8f5-3cb1894ce70e',{method:'POST',headers:{'Content-Type':'application/json','X-Debug-Session-Id':'729d2b'},body:JSON.stringify({sessionId:'729d2b',runId:'login-debug-1',hypothesisId:'H1',location:'api.ts:request:beforeFetch',message:'api request start',data:{method,url:fullUrl,hasBody,hasCsrfHeader:Boolean(headers['X-CSRF-Token'])},timestamp:Date.now()})}).catch(()=>{})
    // #endregion
    const response = await fetch(fullUrl, {
      ...fetchOptions,
      headers,
      signal: controller.signal,
      credentials: 'include',
    });

    clearTimeout(timeoutId);

    const data = await handleResponse(response);
    // #region agent log
    fetch('http://127.0.0.1:7477/ingest/35d9631c-f20d-4a6f-b8f5-3cb1894ce70e',{method:'POST',headers:{'Content-Type':'application/json','X-Debug-Session-Id':'729d2b'},body:JSON.stringify({sessionId:'729d2b',runId:'login-debug-1',hypothesisId:'H3',location:'api.ts:request:afterFetch',message:'api response received',data:{method,url:fullUrl,status:response.status,ok:response.ok,responseError:(data as any)?.error||null},timestamp:Date.now()})}).catch(()=>{})
    // #endregion

    if (!response.ok) {
      console.error(`[API] 请求失败 ${response.status}:`, data);
      throw data;
    }

    console.log('[API] 请求成功:', url);
    return data as T;
  } catch (err: any) {
    clearTimeout(timeoutId);
    if (err?.name === 'AbortError' || err?.code === 20) {
      console.warn('[API] 请求被中断:', url);
      throw { code: 499, error: '请求被中断', aborted: true };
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
