const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
export const PRIVATE_WORKSPACE = import.meta.env.VITE_PRIVATE_WORKSPACE === 'true';
export const PUBLIC_DEMO = import.meta.env.VITE_PUBLIC_DEMO === 'true' && !PRIVATE_WORKSPACE;

export function apiUrl(path: string): string {
  return `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`;
}

export async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  if (import.meta.env.PROD && !API_BASE) {
    throw new Error('VITE_API_BASE_URL is not configured. Set it in Vercel to the deployed GeoSearch API origin, then redeploy.');
  }

  const token = localStorage.getItem('geosearch-token');
  const response = await fetch(apiUrl(path), {
    ...options,
    headers: {
      ...(options?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options?.headers,
    },
  });

  const contentType = response.headers.get('content-type')?.split(';', 1)[0].trim().toLowerCase() ?? '';
  if (contentType !== 'application/json' && !contentType.endsWith('+json')) {
    throw new Error(`GeoSearch expected a JSON response but received ${contentType || 'no content type'} (HTTP ${response.status}). Check that VITE_API_BASE_URL points to the deployed API backend.`);
  }

  if (!response.ok) {
    const data = await response.json() as { detail?: string | { msg: string }[] };
    const detail = data?.detail;
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map((item: {msg: string}) => item.msg).join('. ')
      : `Request failed (${response.status}). Please try again.`);
  }
  return await response.json() as T;
}

export async function apiFetchBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  if (import.meta.env.PROD && !API_BASE) {
    throw new Error('VITE_API_BASE_URL is not configured. Set it in Vercel to the deployed GeoSearch API origin, then redeploy.');
  }

  const token = localStorage.getItem('geosearch-token');
  const response = await fetch(apiUrl(path), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    signal,
  });
  if (!response.ok) {
    const data = await response.json() as { detail?: string };
    throw new Error(typeof data?.detail === 'string'
      ? data.detail
      : `Image request failed (${response.status}). Please try again.`);
  }
  return response.blob();
}

export async function apiDownload(path: string, fallbackFilename: string): Promise<void> {
  if (import.meta.env.PROD && !API_BASE) {
    throw new Error('VITE_API_BASE_URL is not configured. Set it in Vercel to the deployed GeoSearch API origin, then redeploy.');
  }

  const token = localStorage.getItem('geosearch-token');
  const response = await fetch(apiUrl(path), {
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });
  if (!response.ok) {
    const data = await response.json() as { detail?: string };
    throw new Error(typeof data?.detail === 'string'
      ? data.detail
      : `Download failed (${response.status}). Please try again.`);
  }

  const disposition = response.headers.get('content-disposition') ?? '';
  const utf8Filename = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  const plainFilename = disposition.match(/filename="?([^";]+)"?/i)?.[1];
  const filename = utf8Filename
    ? decodeURIComponent(utf8Filename)
    : plainFilename || fallbackFilename;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  return apiFetch<T>(path, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}
