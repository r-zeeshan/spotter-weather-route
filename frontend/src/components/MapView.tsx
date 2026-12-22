import { Map as MLMap, NavigationControl, Popup, setWorkerUrl, type GeoJSONSource, type MapLayerMouseEvent } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import type { ExpressionSpecification } from "@maplibre/maplibre-gl-style-spec";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef } from "react";
import { bounds, riskSegments, truckPosition } from "../lib/geo";
import { RISK_COLORS, RISK_LABELS, ROUTE_COLORS, fmtTime } from "../lib/risk";
import type { Checkpoint, Plan } from "../lib/types";

// MapLibre v6 resolves its worker relative to its own module, which bundlers move.
// Pointing it at the emitted asset works the same in dev and production.
setWorkerUrl(workerUrl);

const STYLE = "https://tiles.openfreemap.org/styles/positron";
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

const riskColorExpr = [
  "match",
  ["get", "level"],
  0, RISK_COLORS[0],
  1, RISK_COLORS[1],
  2, RISK_COLORS[2],
  3, RISK_COLORS[3],
  RISK_COLORS[4],
] as unknown as ExpressionSpecification;

// Per-cell risk at hour h → heatmap weight. Low still shows as a green band so
// the corridor is visible in calm weather; each level up adds clearly more heat.
const heatWeight = (h: number) =>
  ["interpolate", ["linear"], ["get", `r${h}`], 0, 0.22, 1, 0.45, 2, 0.65, 3, 0.85, 4, 1] as unknown as ExpressionSpecification;

interface Props {
  plan: Plan | null;
  selected: number;
  hour: number; // hours after forecast_start, may be fractional while playing
  onSelectRoute: (id: number) => void;
}

// Popup content is built as HTML; escape every interpolated value (defence in depth,
// even though it all comes from our own API).
const esc = (v: unknown) =>
  String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

function popupHtml(cp: Checkpoint, routeName: string): string {
  const w = cp.weather;
  return `
    <div class="pop">
      <div class="pop-head" style="border-color:${RISK_COLORS[cp.risk.level]}">
        <strong>${esc(routeName)} · mile ${esc(cp.mile)}</strong>
        <span class="pill" style="background:${RISK_COLORS[cp.risk.level]}">${esc(cp.risk.label)}</span>
      </div>
      <div>ETA <b>${esc(fmtTime(cp.eta))}</b> (+${cp.hours_from_departure.toFixed(1)} h)</div>
      <table>
        <tr><td>Wind</td><td>${esc(w.wind_mph)} mph <small>(gust ${esc(w.gust_mph)})</small></td><td>${RISK_LABELS[cp.risk.wind]}</td></tr>
        <tr><td>Rain</td><td>${esc(w.rain_in_hr)} in/hr</td><td>${RISK_LABELS[cp.risk.rain]}</td></tr>
        <tr><td>Snow</td><td>${esc(w.snow_in_hr)} in/hr</td><td>${RISK_LABELS[cp.risk.snow]}</td></tr>
        <tr><td>Temp</td><td>${esc(w.temp_f)}°F</td><td></td></tr>
      </table>
      ${cp.risk.driver !== "none" ? `<small>Driven by ${esc(cp.risk.driver)}${cp.risk.driver === "wind" && cp.risk.load_escalated ? " (raised by the load rules)" : ""}</small>` : ""}
    </div>`;
}

export default function MapView({ plan, selected, hour, onSelectRoute }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const pending = useRef<((m: MLMap) => void)[]>([]);
  // Run against the live, loaded map (or queue until it loads).
  const whenReady = (fn: (m: MLMap) => void) =>
    ready.current && map.current ? fn(map.current) : pending.current.push(fn);
  const popup = useRef(new Popup({ closeButton: true, maxWidth: "300px" }));
  const planRef = useRef(plan);
  useEffect(() => {
    planRef.current = plan;
  }, [plan]);

  // Create the map once.
  useEffect(() => {
    const m = new MLMap({ container: el.current!, style: STYLE, center: [-98, 39], zoom: 3.6 });
    m.addControl(new NavigationControl({ showCompass: false }), "top-right");
    m.on("load", () => {
      m.addSource("heat", { type: "geojson", data: EMPTY });
      m.addSource("routes", { type: "geojson", data: EMPTY });
      m.addSource("segments", { type: "geojson", data: EMPTY });
      m.addSource("checkpoints", { type: "geojson", data: EMPTY });
      m.addSource("ends", { type: "geojson", data: EMPTY });
      m.addSource("truck", { type: "geojson", data: EMPTY });

      m.addLayer({
        id: "heat",
        type: "heatmap",
        source: "heat",
        paint: {
          "heatmap-weight": heatWeight(0),
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 3, 0.5, 8, 0.9],
          // Cells are on a 0.5° grid: grow the radius with zoom so they blend into a band.
          "heatmap-radius": ["interpolate", ["exponential", 2], ["zoom"], 3, 16, 6, 120, 9, 960],
          "heatmap-opacity": 0.62,
          "heatmap-color": [
            "interpolate", ["linear"], ["heatmap-density"],
            0, "rgba(47,158,68,0)",
            0.15, "rgba(47,158,68,0.45)",
            0.3, RISK_COLORS[0],
            0.45, RISK_COLORS[1],
            0.6, RISK_COLORS[2],
            0.8, RISK_COLORS[3],
            1, RISK_COLORS[4],
          ],
        },
      });

      m.addLayer({
        id: "routes-other",
        type: "line",
        source: "routes",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": ["get", "color"],
          "line-width": ["case", ["get", "recommended"], 5, 4],
          "line-opacity": 0.55,
          "line-dasharray": ["case", ["get", "recommended"], ["literal", [1, 0]], ["literal", [2, 1.5]]],
        },
      });
      m.addLayer({
        id: "routes-hit",
        type: "line",
        source: "routes",
        paint: { "line-width": 16, "line-opacity": 0 },
      });
      m.addLayer({
        id: "segments-casing",
        type: "line",
        source: "segments",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#ffffff", "line-width": 10 },
      });
      m.addLayer({
        id: "segments",
        type: "line",
        source: "segments",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": riskColorExpr, "line-width": 6 },
      });
      m.addLayer({
        id: "checkpoints",
        type: "circle",
        source: "checkpoints",
        paint: {
          "circle-color": riskColorExpr,
          "circle-radius": ["case", ["get", "selected"], 6, 3.5],
          "circle-opacity": ["case", ["get", "selected"], 1, 0.6],
          "circle-stroke-color": "#fff",
          "circle-stroke-width": ["case", ["get", "selected"], 2, 1],
        },
      });
      m.addLayer({
        id: "ends",
        type: "circle",
        source: "ends",
        paint: { "circle-radius": 8, "circle-color": "#212529", "circle-stroke-color": "#fff", "circle-stroke-width": 3 },
      });
      m.addLayer({
        id: "ends-label",
        type: "symbol",
        source: "ends",
        layout: { "text-field": ["get", "label"], "text-offset": [0, 1.4], "text-size": 12, "text-font": ["Noto Sans Bold"] },
        paint: { "text-halo-color": "#fff", "text-halo-width": 2, "text-color": "#212529" },
      });
      m.addLayer({
        id: "truck",
        type: "circle",
        source: "truck",
        paint: { "circle-radius": 9, "circle-color": "#212529", "circle-stroke-color": "#ffd43b", "circle-stroke-width": 4 },
      });

      m.on("click", "checkpoints", (e: MapLayerMouseEvent) => {
        const f = e.features?.[0];
        const p = planRef.current;
        if (!f || !p) return;
        const route = p.routes[f.properties.route as number];
        const cp = route.checkpoints[f.properties.idx as number];
        popup.current.setLngLat([cp.lon, cp.lat]).setHTML(popupHtml(cp, route.name)).addTo(m);
      });
      m.on("click", "routes-hit", (e: MapLayerMouseEvent) => {
        const hitCheckpoint = m.queryRenderedFeatures(e.point, { layers: ["checkpoints"] }).length > 0;
        const f = e.features?.[0];
        if (f && !hitCheckpoint) onSelectRoute(f.properties.id as number);
      });
      for (const layer of ["checkpoints", "routes-hit"]) {
        m.on("mouseenter", layer, () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", layer, () => (m.getCanvas().style.cursor = ""));
      }
      ready.current = true;
      pending.current.splice(0).forEach((fn) => fn(m));
    });
    map.current = m;
    return () => {
      ready.current = false;
      pending.current = [];
      map.current = null;
      m.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Data that only changes when a new plan (or selection) arrives.
  useEffect(() => {
    const apply = (m: MLMap) => {
      const src = (id: string) => m.getSource(id) as GeoJSONSource;
      popup.current.remove();
      if (!plan) {
        ["heat", "routes", "segments", "checkpoints", "ends", "truck"].forEach((s) => src(s).setData(EMPTY));
        return;
      }
      src("heat").setData({
        type: "FeatureCollection",
        features: plan.heatmap.points.map((p) => ({
          type: "Feature",
          // Flat r0..r48 properties: MapLibre can't index arrays inside GeoJSON properties.
          properties: Object.fromEntries(p.risk.map((v, h) => [`r${h}`, v])),
          geometry: { type: "Point", coordinates: [p.lon, p.lat] },
        })),
      });
      src("routes").setData({
        type: "FeatureCollection",
        features: plan.routes
          .filter((r) => r.id !== selected)
          .map((r) => ({
            type: "Feature",
            properties: { id: r.id, color: ROUTE_COLORS[r.id], recommended: r.id === plan.recommended },
            geometry: { type: "LineString", coordinates: r.geometry },
          })),
      });
      const sel = plan.routes.find((r) => r.id === selected) ?? plan.routes[0];
      src("segments").setData(riskSegments(sel));
      src("checkpoints").setData({
        type: "FeatureCollection",
        features: plan.routes.flatMap((r) =>
          r.checkpoints.map((c, idx) => ({
            type: "Feature" as const,
            properties: { route: r.id, idx, level: c.risk.level, selected: r.id === sel.id },
            geometry: { type: "Point" as const, coordinates: [c.lon, c.lat] },
          })),
        ),
      });
      src("ends").setData({
        type: "FeatureCollection",
        features: [
          { type: "Feature", properties: { label: "A" }, geometry: { type: "Point", coordinates: [plan.origin.lon, plan.origin.lat] } },
          { type: "Feature", properties: { label: "B" }, geometry: { type: "Point", coordinates: [plan.destination.lon, plan.destination.lat] } },
        ],
      });
      // Draw selected checkpoints above the others.
      m.setLayoutProperty("checkpoints", "circle-sort-key", ["case", ["get", "selected"], 1, 0]);
    };
    whenReady(apply);
  }, [plan, selected]);

  // Fit to the routes once per plan.
  useEffect(() => {
    if (!plan) return;
    const fit = (m: MLMap) => m.fitBounds(bounds(plan.routes), { padding: { top: 60, bottom: 140, left: 60, right: 60 }, duration: 800 });
    whenReady(fit);
  }, [plan]);

  // Heatmap repaints only when the whole hour changes; the truck moves every frame.
  const heatHour = Math.min(48, Math.floor(hour));
  useEffect(() => {
    if (!plan) return;
    whenReady((m) => m.setPaintProperty("heat", "heatmap-weight", heatWeight(heatHour)));
  }, [heatHour, plan]);

  useEffect(() => {
    if (!plan) return;
    const sel = plan.routes.find((r) => r.id === selected) ?? plan.routes[0];
    const offset = (Date.parse(plan.forecast_start) - Date.parse(plan.departure)) / 3.6e6;
    const pos = truckPosition(sel, hour + offset);
    whenReady((m) =>
      (m.getSource("truck") as GeoJSONSource).setData(
        pos ? { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: pos } } : EMPTY,
      ),
    );
  }, [hour, plan, selected]);

  return <div ref={el} className="map" />;
}
