import { memo } from "react";
import { RISK_LABELS, ROUTE_COLORS, fmtDuration, fmtTime, riskColor } from "../lib/risk";
import type { Plan } from "../lib/types";

const SOURCE_LABEL: Record<string, string> = {
  primary: "Fastest truck route (ORS)",
  "ors-alternative": "ORS alternative route",
  detour: "Alternative via regional detour",
};

interface Props {
  plan: Plan;
  selected: number;
  onSelect: (id: number) => void;
}

function RouteList({ plan, selected, onSelect }: Props) {
  const routes = [...plan.routes].sort((a, b) => a.rank - b.rank);
  return (
    <div className="routes">
      <p className="reason">{plan.reason}</p>
      {routes.map((r) => {
        const rec = r.id === plan.recommended;
        const total = r.distance_miles || 1;
        // Mileage share per risk level, for the stacked bar.
        const share = [0, 0, 0, 0, 0];
        r.checkpoints.forEach((c, i) => {
          const next = r.checkpoints[i + 1];
          if (next) share[c.risk.level] += next.mile - c.mile;
        });
        return (
          <button
            key={r.id}
            className={`route-card ${selected === r.id ? "selected" : ""}`}
            onClick={() => onSelect(r.id)}
            style={{ borderLeftColor: ROUTE_COLORS[r.id] }}
          >
            <div className="route-head">
              <strong>{r.name}</strong>
              {rec && <span className="badge">Recommended</span>}
              <span className="worst" style={{ background: riskColor(r.worst) }}>
                worst: {RISK_LABELS[r.worst]}
              </span>
            </div>
            <div className="route-stats">
              <span>{r.distance_miles.toLocaleString()} mi</span>
              <span>{fmtDuration(r.duration_s)}</span>
              <span>arrive {fmtTime(r.arrival)}</span>
            </div>
            <small className="source">{SOURCE_LABEL[r.source]}</small>
            <div className="riskbar" aria-label="miles by risk level">
              {share.map((mi, lvl) =>
                mi > 0 ? (
                  <i
                    key={lvl}
                    style={{ width: `${(mi / total) * 100}%`, background: riskColor(lvl) }}
                    title={`${RISK_LABELS[lvl]}: ${mi.toFixed(0)} mi`}
                  />
                ) : null,
              )}
            </div>
            <dl className="route-metrics">
              <div>
                <dt>Severe+ mi</dt>
                <dd>{r.summary.severe_miles}</dd>
              </div>
              <div>
                <dt>High mi</dt>
                <dd>{r.summary.high_miles}</dd>
              </div>
              <div>
                <dt>Avg risk</dt>
                <dd>{r.summary.avg_risk.toFixed(2)}</dd>
              </div>
              <div>
                <dt>Checkpoints</dt>
                <dd>{r.checkpoints.length}</dd>
              </div>
            </dl>
            {r.summary.no_travel_miles > 0 && (
              <p className="warn">{r.summary.no_travel_miles} mi in No Travel conditions</p>
            )}
          </button>
        );
      })}
    </div>
  );
}

// Playback re-renders the app every frame; the cards only change with the plan or selection.
export default memo(RouteList);
