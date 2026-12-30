"use client";
import { useEffect, useState } from "react";

export const NEEDS_DATA = "needs-data: ";
export const SERVER_TROUBLE = "gl-server-trouble";       // <Waking> listens, and checks whether the server is asleep

/** fetch, telling <Waking> when the server doesn't answer properly. */
export async function call(path: string, init?: RequestInit): Promise<Response> {
  try {
    const r = await fetch(path, init);
    if (r.status >= 500) window.dispatchEvent(new Event(SERVER_TROUBLE));
    return r;
  } catch (e) {
    window.dispatchEvent(new Event(SERVER_TROUBLE));
    throw e;
  }
}

export async function getJSON<T>(path: string): Promise<T> {
  const r = await call(path, { cache: "no-store" });
  // 409: the page works, but a file it needs hasn't been loaded. <Status> shows that as a note, not a failure.
  if (r.status === 409) throw new Error(NEEDS_DATA + ((await r.json().catch(() => ({}))).detail ?? "No data yet"));
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
  return r.json();
}

export async function postJSON<T>(path: string, body?: unknown): Promise<T> {
  const r = await call(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) {
    const { detail, suggestions } = await r.json().catch(() => ({}));
    throw Object.assign(new Error(detail ?? r.statusText), { status: r.status, suggestions });
  }
  return r.json();
}

export async function upload<T>(path: string, file: File): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  const r = await call(path, { method: "POST", body });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "The file could not be read");
  return r.json();
}

/** Several parts of a page often need the same answer. While one request for it is on its way, they share it: a browser
 *  sends only six at a time, so repeats would hold up everything behind them. */
const onTheWay = new Map<string, Promise<unknown>>();
function share<T>(path: string): Promise<T> {
  let asked = onTheWay.get(path);
  if (!asked) onTheWay.set(path, asked = getJSON<T>(path).finally(() => onTheWay.delete(path)));
  return asked as Promise<T>;
}

/** Fetch on mount and whenever `path` changes. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    if (!path) return;
    let live = true;
    setLoading(true);
    setError(null);
    share<T>(path)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(String(e.message ?? e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [path]);
  return { data, error, loading };
}

export const qs = (o: Record<string, string>) => new URLSearchParams(o).toString();
