import { memo, useState, type FormEvent } from "react";
import type { Place, PlanRequest, Scenario } from "../lib/types";
import PlaceInput from "./PlaceInput";

function localInputValue(d: Date): string {
  const off = d.getTimezoneOffset() * 60000;
  return new Date(d.getTime() - off).toISOString().slice(0, 16);
}

const nextHour = () => {
  const d = new Date();
  d.setMinutes(0, 0, 0);
  d.setHours(d.getHours() + 1);
  return d;
};

const SCENARIOS: [Scenario, string][] = [
  ["live", "Live forecast"],
  ["storm", "Demo storm"],
];

interface Props {
  loading: boolean;
  onSubmit: (req: PlanRequest) => void;
}

function TripForm({ loading, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(null);
  const [dest, setDest] = useState<Place | null>(null);
  const [departure, setDeparture] = useState(localInputValue(nextHour()));
  const [load, setLoad] = useState(35000);
  const [interval, setIntervalMi] = useState<10 | 25 | 50>(25);
  const [scenario, setScenario] = useState<Scenario>("live");

  const ready = origin && dest && departure && load >= 0;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!origin || !dest) return;
    onSubmit({
      origin,
      destination: dest,
      departure: new Date(departure).toISOString(),
      load_lbs: load,
      interval_miles: interval,
      scenario,
    });
  };

  return (
    <form className="trip-form" onSubmit={submit}>
      <PlaceInput label="Origin" onChange={setOrigin} placeholder="e.g. Denver, CO" />
      <PlaceInput label="Destination" onChange={setDest} placeholder="e.g. Salt Lake City, UT" />
      <div className="row">
        <label className="field">
          <span>Departure</span>
          <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} required />
        </label>
        <label className="field narrow">
          <span>Load (lb)</span>
          <input
            type="number"
            min={0}
            max={200000}
            step={500}
            value={load}
            onChange={(e) => setLoad(Number(e.target.value))}
            required
          />
        </label>
      </div>
      <div className="field">
        <span>Weather checkpoint every</span>
        <div className="segmented" role="radiogroup">
          {([10, 25, 50] as const).map((v) => (
            <button
              type="button"
              key={v}
              role="radio"
              aria-checked={interval === v}
              className={interval === v ? "on" : ""}
              onClick={() => setIntervalMi(v)}
            >
              {v} mi
            </button>
          ))}
        </div>
      </div>
      <div className="field">
        <span>Weather</span>
        <div className="segmented" role="radiogroup">
          {SCENARIOS.map(([v, label]) => (
            <button
              type="button"
              key={v}
              role="radio"
              aria-checked={scenario === v}
              className={scenario === v ? "on" : ""}
              onClick={() => setScenario(v)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <button className="primary" disabled={!ready || loading}>
        {loading ? "Planning routes…" : "Find safest route"}
      </button>
    </form>
  );
}

export default memo(TripForm);
