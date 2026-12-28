import { useCallback, useEffect, useRef, useState } from 'react';

export async function api<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${url}`, options);
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      payload && typeof payload === 'object' && 'detail' in payload ? payload.detail : null;
    throw new Error(
      typeof detail === 'string'
        ? detail
        : `Request failed (${response.status}). Please try again.`,
    );
  }
  return payload as T;
}

export function useApi<T>(url: string | null, poll = 0) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{
    key: string | null;
    data?: T;
    error?: string;
    loading: boolean;
  }>({
    key: url,
    loading: !!url,
  });
  const refresh = useCallback(() => setAttempt((value) => value + 1), []);
  const serial = useRef(0);
  useEffect(() => {
    const controller = new AbortController();
    const current = ++serial.current;
    if (!url) {
      setState({ key: null, loading: false });
      return () => controller.abort();
    }
    setState((previous) => ({
      key: url,
      loading: true,
      data: previous.key === url ? previous.data : undefined,
    }));
    let pending = false;
    async function load() {
      if (pending) return;
      pending = true;
      try {
        const data = await api<T>(url!, { signal: controller.signal });
        if (serial.current === current && !controller.signal.aborted)
          setState({ key: url, data, loading: false });
      } catch (error) {
        if (!controller.signal.aborted && serial.current === current) {
          setState((previous) => ({
            ...previous,
            key: url,
            loading: false,
            error: error instanceof Error ? error.message : 'Unable to connect. Please retry.',
          }));
        }
      } finally {
        pending = false;
      }
    }
    void load();
    const timer = poll ? window.setInterval(() => void load(), poll) : undefined;
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [url, poll, attempt]);
  const currentState: typeof state = state.key === url ? state : { key: url, loading: !!url };
  return { ...currentState, refresh };
}
