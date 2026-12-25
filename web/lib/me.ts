"use client";
import { useApi } from "./api";

export type Me = { mode: string; user: string | null; role: string | null };

/** Can this person build and change things? Viewers only look (ROLE_NEEDED in api/main.py, which is what enforces it).
 *  null while we don't know yet, so a button never shows and then disappears. */
export function useCanEdit(): boolean | null {
  const { data, error } = useApi<Me>("/api/auth/me");
  if (error) return true;                                   // the server still refuses what it should
  return data && (data.mode !== "accounts" || data.role === "analyst" || data.role === "admin");
}
