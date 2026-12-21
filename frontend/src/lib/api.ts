import type { Place, Plan, PlanRequest } from "./types";

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

async function handle<T>(res: Response): Promise<T> {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = body?.detail ?? Object.values(body ?? {}).flat().join(" ") ?? res.statusText;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return body as T;
}

// Session cache: retyping or backspacing to an earlier query is instant.
const geoCache = new Map<string, Place[]>();

export function cachedGeocode(q: string): Place[] | undefined {
  return geoCache.get(q.trim().toLowerCase());
}

export async function geocode(q: string, signal?: AbortSignal): Promise<Place[]> {
  const key = q.trim().toLowerCase();
  const hit = geoCache.get(key);
  if (hit) return hit;
  const res = await fetch(`${BASE}/api/geocode/?q=${encodeURIComponent(key)}`, { signal });
  const places = await handle<Place[]>(res);
  geoCache.set(key, places);
  return places;
}

export async function plan(req: PlanRequest): Promise<Plan> {
  const res = await fetch(`${BASE}/api/plan/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  return handle<Plan>(res);
}
