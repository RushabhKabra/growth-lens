"use client";
import { useState } from "react";
import { getJSON } from "@/lib/api";

/** "Show the SQL" disclosure: loads sql/<file> on first open, so the query behind a screen is one click away. */
export default function SqlPeek({ name, note }: { name: string; note?: string }) {
  const [sql, setSql] = useState<{ path: string; sql: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  return (
    <details className="sql-peek" onToggle={(e) => {
      if ((e.target as HTMLDetailsElement).open && !sql) {
        getJSON<{ path: string; sql: string }>(`/api/sql/${name}`).then(setSql).catch((x) => setErr(String(x.message ?? x)));
      }
    }}>
      <summary>Show the SQL{sql ? ` (${sql.path})` : ""}</summary>
      {note && <p className="small muted">{note}</p>}
      {err && <p className="error">{err}</p>}
      {sql && <pre className="methods" data-testid={`sql-${name}`}>{sql.sql}</pre>}
    </details>
  );
}
