export const RISK_LABELS = ["Low", "Moderate", "High", "Severe", "No Travel"];
export const RISK_COLORS = ["#2f9e44", "#f0b400", "#f76707", "#e03131", "#6f1d9b"];
export const ROUTE_COLORS = ["#1c7ed6", "#0ca678", "#ae3ec9"];

export const riskColor = (level: number) => RISK_COLORS[Math.max(0, Math.min(4, level))];

export function fmtDuration(seconds: number): string {
  const total = Math.round(seconds / 60);
  const h = Math.floor(total / 60);
  const m = total % 60;
  return h ? `${h}h ${m}m` : `${m}m`;
}

export function fmtTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
}
