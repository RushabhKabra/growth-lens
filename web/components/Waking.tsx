"use client";
import { useEffect, useState } from "react";
import { SERVER_TROUBLE } from "@/lib/api";

const healthy = async (): Promise<boolean> => {
  try {
    const r = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(25_000) });
    return r.ok && (await r.json()).ok === true;          // a host's own "starting" page is not our JSON
  } catch {
    return false;
  }
};

/** On a free host the server sleeps when nobody uses it. Say so and wait, instead of a page of errors.
 *  Checked when the site opens and whenever a request fails; the page reloads once the server answers. */
export default function Waking() {
  const [asleep, setAsleep] = useState(false);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    let live = true, checking = false;
    const check = async () => {
      if (checking) return;
      checking = true;
      const notice = setTimeout(() => live && setAsleep(true), 6_000);
      const since = Date.now();
      let waited = false;
      while (live && !(await healthy())) {
        waited = true;
        setAsleep(true);
        if (Date.now() - since > 240_000) setSlow(true);
        await new Promise((r) => setTimeout(r, 3_000));
      }
      clearTimeout(notice);
      checking = false;
      if (!live) return;
      if (waited) window.location.reload();
      else setAsleep(false);
    };
    check();
    window.addEventListener(SERVER_TROUBLE, check);
    return () => {
      live = false;
      window.removeEventListener(SERVER_TROUBLE, check);
    };
  }, []);
  if (!asleep) return null;
  return (
    <div className="waking" role="status" data-testid="waking">
      <div className="card">
        <h2>Waking up Growth Lens</h2>
        <p>{slow ? "This is taking longer than usual. The server may be down; try again later."
          : "The server sleeps when nobody is using it. This takes a minute or two, and the page opens by itself."}</p>
      </div>
    </div>
  );
}
