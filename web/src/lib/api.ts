/**
 * The jimbo-ui config section's API client (jimbo-ui reference: the app's `api` with getTheme, setTheme,
 * resetTheme, uploadBrandAsset, removeBrandAsset). traqfreq saves the look on its own server
 * (/api/theme, /api/brand/favicon, in its data folder), so it is the app-wide default for everyone.
 * traqfreq's other calls are in src/app/api.ts.
 */
import type { SavedTheme, Theme } from "./theme";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  if (!r.ok) {
    let detail = `${r.status}`;
    try { detail = ((await r.json()) as { detail?: string }).detail ?? detail; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return (await r.json()) as T;
}

export const api = {
  getTheme: () => call<{ theme: SavedTheme; faviconUrl: string | null }>("/api/theme"),
  setTheme: (theme: Theme) => call<{ theme: Theme }>("/api/theme", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ theme }),
  }),
  resetTheme: () => call<{ ok: true }>("/api/theme", { method: "DELETE" }),
  uploadBrandAsset: (_asset: "favicon", file: File) => call<{ ok: true }>("/api/brand/favicon", {
    method: "PUT", headers: { "Content-Type": file.type || "application/octet-stream" }, body: file,
  }),
  removeBrandAsset: (_asset: "favicon") => call<{ ok: true }>("/api/brand/favicon", { method: "DELETE" }),
};
