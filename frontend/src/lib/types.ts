export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface RiskInfo {
  level: number;
  label: string;
  wind: number;
  rain: number;
  snow: number;
  driver: "wind" | "rain" | "snow" | "none";
  load_escalated: boolean;
}

export interface Checkpoint {
  lon: number;
  lat: number;
  mile: number;
  eta: string;
  hours_from_departure: number;
  weather: { wind_mph: number; gust_mph: number; rain_in_hr: number; snow_in_hr: number; temp_f: number };
  risk: RiskInfo;
}

export interface Route {
  id: number;
  name: string;
  source: "primary" | "ors-alternative" | "detour";
  distance_miles: number;
  duration_s: number;
  arrival: string;
  geometry: [number, number][];
  checkpoints: Checkpoint[];
  summary: { no_travel_miles: number; severe_miles: number; high_miles: number; avg_risk: number };
  worst: number;
  rank: number;
}

export interface HeatPoint {
  lat: number;
  lon: number;
  risk: number[];
}

export interface Plan {
  origin: Place;
  destination: Place;
  departure: string;
  forecast_start: string;
  load_lbs: number;
  interval_miles: number;
  scenario: Scenario;
  routes: Route[];
  recommended: number;
  reason: string;
  heatmap: { hours: number; points: HeatPoint[] };
}

export type Scenario = "live" | "storm";

export interface PlanRequest {
  origin: Place;
  destination: Place;
  departure: string;
  load_lbs: number;
  interval_miles: 10 | 25 | 50;
  scenario: Scenario;
}
