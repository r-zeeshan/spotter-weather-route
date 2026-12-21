import { useEffect, useMemo, useRef, useState } from "react";
import { RISK_COLORS, RISK_LABELS } from "../lib/risk";
import type { Plan } from "../lib/types";

interface Props {
  plan: Plan;
  hour: number;
  onChange: (h: number) => void;
}

const PLAY_HOURS_PER_SEC = 4;

export default function ForecastSlider({ plan, hour, onChange }: Props) {
  // Hour at which playback started; null when paused.
  const [playFrom, setPlayFrom] = useState<number | null>(null);
  const playing = playFrom !== null;
  const raf = useRef(0);

  useEffect(() => {
    if (playFrom === null) return;
    const t0 = performance.now();
    const tick = (now: number) => {
      const next = playFrom + ((now - t0) / 1000) * PLAY_HOURS_PER_SEC;
      if (next >= 48) {
        onChange(48);
        setPlayFrom(null);
        return;
      }
      onChange(next);
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [playFrom, onChange]);

  // Corridor-wide count of cells at each level for this hour.
  const h = Math.min(48, Math.floor(hour));
  const counts = useMemo(() => {
    const c = [0, 0, 0, 0, 0];
    for (const p of plan.heatmap.points) c[p.risk[h]]++;
    return c;
  }, [plan, h]);

  const at = new Date(Date.parse(plan.forecast_start) + h * 3.6e6);
  const tripHours = Math.max(...plan.routes.map((r) => r.duration_s)) / 3600;
  const depOffset = (Date.parse(plan.departure) - Date.parse(plan.forecast_start)) / 3.6e6;

  return (
    <div className="slider-panel">
      <div className="slider-top">
        <button
          className="play"
          onClick={() => setPlayFrom(playing ? null : hour >= 48 ? 0 : hour)}
          aria-label={playing ? "Pause" : "Play forecast"}
        >
          {playing ? "❚❚" : "▶"}
        </button>
        <div className="slider-time">
          <strong>+{h} h</strong>
          <span>{at.toLocaleString(undefined, { weekday: "short", hour: "numeric", timeZoneName: "short" })}</span>
        </div>
        <div className="slider-counts" title="Corridor cells by risk at this hour">
          {counts.map((n, lvl) =>
            n ? (
              <span key={lvl}>
                <i style={{ background: RISK_COLORS[lvl] }} />
                {n} {RISK_LABELS[lvl]}
              </span>
            ) : null,
          )}
        </div>
      </div>
      <div className="slider-track">
        <div
          className="trip-window"
          style={{ left: `${(depOffset / 48) * 100}%`, width: `${Math.min(100, (tripHours / 48) * 100)}%` }}
          title="Trip duration (longest route)"
        />
        <input
          type="range"
          min={0}
          max={48}
          step={1}
          value={h}
          onChange={(e) => {
            setPlayFrom(null);
            onChange(Number(e.target.value));
          }}
          aria-label="Forecast hour"
        />
      </div>
      <div className="slider-ticks">
        {[0, 12, 24, 36, 48].map((t) => (
          <span key={t}>{t}h</span>
        ))}
      </div>
    </div>
  );
}
