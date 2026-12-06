import { useSession } from '../stores/session';
import type { Session } from '../types/music';

export class ApiError extends Error {
  constructor(message: string, public status: number, public code: string,
    public details?: Record<string, unknown>) {
    super(message);
  }
}

let ongoingRefresh: Promise<boolean> | undefined;
export function refreshSession() {
  ongoingRefresh ??= (async () => {
    const response = await fetch('/api/v1/auth/refresh', {
      method: 'POST', credentials: 'same-origin', headers: { 'X-Music-Client': '1' },
    });
    if (response.status === 401) {
      useSession.getState().setSession(null);
      return false;
    }
    if (!response.ok) await throwError(response);
    const payload = await response.json() as { data: Session };
    useSession.getState().setSession(payload.data);
    return true;
  })().finally(() => { ongoingRefresh = undefined; });
  return ongoingRefresh;
}

async function throwError(response: Response): Promise<never> {
  const body = await response.json().catch(() => null) as
    { error?: { code?: string; message?: string } & Record<string, unknown> } | null;
  throw new ApiError(body?.error?.message ?? '请求失败，请稍后再试', response.status,
    body?.error?.code ?? 'http_error', body?.error);
}

type Options = { method?: string; body?: unknown; signal?: AbortSignal; public?: boolean };
async function request(path: string, options: Options = {}, retry = true): Promise<Response> {
  const state = useSession.getState();
  const headers = new Headers({ 'X-Music-Client': '1' });
  if (state.access && !options.public) headers.set('Authorization', `Bearer ${state.access}`);
  const body = options.body instanceof FormData ? options.body : options.body === undefined
    ? undefined : JSON.stringify(options.body);
  if (typeof body === 'string') headers.set('Content-Type', 'application/json');
  const response = await fetch(`/api/v1${path}`, {
    method: options.method ?? 'GET', body, headers, signal: options.signal, credentials: 'same-origin',
  });
  if (response.status === 401 && retry && !options.public && await refreshSession()) {
    return request(path, options, false);
  }
  if (!response.ok) await throwError(response);
  return response;
}

export async function api<T>(path: string, options?: Options): Promise<T> {
  return ((await (await request(path, options)).json()) as { data: T }).data;
}

export async function download(path: string, filename: string, options?: Options) {
  const blob = await (await request(path, options)).blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function params(values: Record<string, string | number | undefined>) {
  const query = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== '') query.set(key, String(value));
  });
  const result = query.toString();
  return result ? `?${result}` : '';
}

export function formatDate(value: string) {
  if (/^\d{4}-\d\d-\d\dT/.test(value) && !/(?:Z|[+-]\d\d:\d\d)$/.test(value)) value += 'Z';
  return new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
}
