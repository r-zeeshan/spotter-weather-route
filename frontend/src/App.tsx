import { useCallback, useState } from "react";
import ForecastSlider from "./components/ForecastSlider";
import MapView from "./components/MapView";
import RouteList from "./components/RouteList";
import TripForm from "./components/TripForm";
import { plan as fetchPlan } from "./lib/api";
import { RISK_COLORS, RISK_LABELS } from "./lib/risk";
import type { Plan, PlanRequest } from "./lib/types";

export default function App() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [selected, setSelected] = useState(0);
  const [hour, setHour] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (req: PlanRequest) => {
    setLoading(true);
    setError(null);
    try {
      const p = await fetchPlan(req);
      setPlan(p);
      setSelected(p.recommended);
      setHour(0);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const onHour = useCallback((h: number) => setHour(h), []);

  return (
    <div className="app">
      <aside className="sidebar">
        <header>
          <h1>Weather-Aware Truck Routing</h1>
          <p>Three route options, weather at each checkpoint's ETA, ranked by risk then time.</p>
        </header>
        <TripForm loading={loading} onSubmit={submit} />
        {error && <div className="error">{error}</div>}
        {plan?.scenario === "storm" && (
          <div className="demo-note">Demo storm: a synthetic storm is layered on the real forecast to show how risk changes the pick.</div>
        )}
        {plan && <RouteList plan={plan} selected={selected} onSelect={setSelected} />}
        {!plan && !loading && (
          <p className="hint">Pick an origin and destination to compare routes. Click a checkpoint on the map for its forecast.</p>
        )}
      </aside>
      <main className="map-wrap">
        <MapView plan={plan} selected={selected} hour={hour} onSelectRoute={setSelected} />
        <div className="legend">
          {RISK_LABELS.map((l, i) => (
            <span key={l}>
              <i style={{ background: RISK_COLORS[i] }} />
              {l}
            </span>
          ))}
          <small>Route & checkpoints: risk at the truck's ETA. Heatmap: corridor risk at the slider hour. Times in your time zone.</small>
        </div>
        {plan && <ForecastSlider plan={plan} hour={hour} onChange={onHour} />}
        {loading && <div className="loading">Fetching routes and forecasts…</div>}
      </main>
    </div>
  );
}
