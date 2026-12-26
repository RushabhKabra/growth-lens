"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { getJSON, postJSON } from "@/lib/api";

export type Load = {
  id: string; kind: "file" | "rebuild"; who: string; file: string | null; status: "running" | "done" | "held" | "failed";
  step: string | null; steps: string[]; seconds: number; usual_seconds: number | null; started_at: string; error: string | null;
  result: { issues?: number; saved_to?: string; pipeline?: { issues: number } } | null;
};

/** The load running on the server (growthlens/loads.py), whoever started it. It carries on if the page is closed, and
 *  the page picks it up again when opened. `onDone` runs when one that was seen running finishes well. */
export function useLoad(enabled: boolean, onDone: (l: Load) => void) {
  const [load, setLoad] = useState<Load | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const done = useRef(onDone);
  done.current = onDone;
  const id = load?.id, running = load?.status === "running";

  useEffect(() => {
    if (!enabled) return;
    let live = true;
    // one that finished before the page was opened isn't news; one that is held or failed still needs somebody
    getJSON<Load | null>("/api/loads/current").then((l) => { if (live && l && l.status !== "done") setLoad((now) => now ?? l); }, () => {});
    return () => { live = false; };
  }, [enabled]);

  useEffect(() => {
    if (!running) return;
    let live = true, timer: ReturnType<typeof setTimeout>;
    const look = async () => {
      try {
        const l = await getJSON<Load | null>("/api/loads/current");
        if (!live) return;
        if (l?.id === id && l?.status === "done") { setLoad(null); done.current(l); return; }
        setLoad(l?.status === "done" ? null : l);
        if (l?.status !== "running") return;
      } catch { /* the server is restarting, perhaps: keep asking */ }
      if (live) timer = setTimeout(look, 1000);
    };
    timer = setTimeout(look, 1000);
    return () => { live = false; clearTimeout(timer); };
  }, [id, running]);

  const start = useCallback(async (path: string, body: object) => {
    setStarting(true); setError(null);
    try { setLoad(await postJSON<Load>(path, body)); } catch (e) { setError(String((e as Error).message)); } finally { setStarting(false); }
  }, []);
  const dismiss = useCallback(() => {
    setLoad((l) => { if (l) postJSON("/api/loads/dismiss", { id: l.id }).catch(() => {}); return null; });
  }, []);
  return { load, error, start, dismiss, busy: running || starting };
}
