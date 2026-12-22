# Weather-Aware Truck Routing

A React + Django app that compares three truck routes between two places. It checks the forecast at every checkpoint for the hour the truck will actually be there, applies the risk and load rules, and recommends the safest route. A weather heatmap along the trip corridor has a 0–48 hour forecast slider.

**Live app:** https://weather-web-production-f88c5400.up.railway.app · **API:** https://weather-api-production-68a1ed49.up.railway.app/api/health/ · **Walkthrough:** _TBD_

## How it works

```
origin, destination, departure, load, interval
        │
        ▼
 OpenRouteService (driving-hgv) ── 3 route options
        │
        ▼
 ETA at every route vertex  (from ORS per-step durations, not a flat average speed)
        │
        ▼
 Checkpoints every 10 / 25 / 50 mi  + destination
        │
        ▼
 Open-Meteo hourly forecast, one batched request window
   ├─ checkpoint → forecast hour at its ETA → risk (wind / rain / snow + load rules)
   └─ corridor grid (route ±40 mi, 0.5° cells) → risk for hours 0–48 → heatmap
        │
        ▼
 Score each route → rank → recommendation + reason
```

### Risk rules (`backend/routing/services/risk.py`)

Each checkpoint gets the worst of its wind, rain and snow levels. The load rules run on wind first:

- ≥55 mph is **No Travel** for any load
- 45–54 mph with a load over 30,000 lb is **No Travel**
- 35–44 mph with a load over 40,000 lb is **Severe**

The brief's ranges share their edges (rain "0.10–0.25" and "0.25–0.50"). A shared edge goes to the more severe band. The exception is No Travel, where the brief says strictly ">" (rain > 1.00, snow > 3.0). Every edge has a unit test.

### Recommendation (`backend/routing/services/recommend.py`)

Each checkpoint stands for the road from itself to the next checkpoint, so the miles add up to the full route length. Routes are compared in order on:

1. No Travel miles. These aren't in the brief's list, but a No Travel mile is worse than a Severe one, so they're compared first.
2. Severe miles, counting No Travel miles too.
3. High miles.
4. Average risk, weighted by distance (0 = Low … 4 = No Travel).
5. Travel time.

The UI shows which of these decided the recommendation.

### Weather

- **Source:** [Open-Meteo](https://open-meteo.com). It's free, needs no key, and returns hourly data in mph and inches. Rain is `rain + showers`, so convective rain isn't missed. Snow is the hourly `snowfall`, in inches. Wind risk uses sustained wind; gusts are shown in the popup but not scored, since the brief says "wind".
- **Timing:** each checkpoint reads the forecast hour nearest the truck's ETA there.
- **Batching:** all checkpoints on all routes and every heatmap cell are fetched over one hourly window, in groups of 50 locations per request, run in parallel. Points in the same 0.1° cell (about 7 mi) share a lookup, so overlapping routes cost almost nothing extra. If a trip would still need more than 300 lookups, such as coast to coast every 10 mi, the cell size grows in steps up to 0.5° so the plan fits Open-Meteo's per-minute limit. A stalled request times out after 12 s and is retried once.

### Routing

- **Source:** [OpenRouteService](https://openrouteservice.org) with the `driving-hgv` profile, at its current `api.heigit.org` address. The old `api.openrouteservice.org` host was shut down in November 2026. The truck's gross weight goes in as a restriction, so ORS avoids roads with weight limits.
- **Alternatives on long trips:** ORS only returns alternative routes for trips under about 100 km. For longer trips, the backend requests routes through detour waypoints pushed sideways from the trip's midpoint. Detour points can sit in open country, so they're allowed to snap to the nearest road at any distance. Detours are requested in left/right pairs in parallel. The backend throws out duplicates and anything more than 60% longer than the main route. Each route card shows whether it came from ORS directly or from a detour.

### Map and heatmap performance

- **One request per plan:** the plan response includes the risk level for every corridor cell for all 49 hours.
- **Scrubbing is cheap:** cell values are stored as flat `r0..r48` properties. Moving the slider or pressing play changes one `heatmap-weight` paint expression and moves the truck marker. There are no network calls and no GeoJSON rebuilds while scrubbing.
- **Selected route:** drawn in segments colored by checkpoint risk. The other routes are drawn dashed.
- **Checkpoints:** click one for its ETA, wind/gust, rain, snow, temperature, the level for each factor, and which factor set the overall level.

## Demo storm

Real weather is often calm, which leaves every route green and hides the risk logic. The **Weather → Demo storm** toggle adds a synthetic storm cell on top of the real forecast. It is placed where the fastest route's truck will be about 45% into the trip, and it drifts east-northeast over the hours. Its core reaches No Travel wind and heavy rain, or snow below freezing. Everything after that is the normal pipeline: the same risk rules, load rules, ranking and heatmap. The toggle is labelled in the UI, and `scenario` is echoed in the response, so it can't be mistaken for a real forecast. Try Denver → Chicago at 20,000 lb and then 45,000 lb to see the load rules change the outcome.

## Design decisions

- **Forecast at the ETA, not now:** each checkpoint reads the forecast hour in which the truck actually reaches it. One batched hourly window covers the whole trip, so this costs nothing extra.
- **Open-Meteo for weather:** free, keyless, hourly to 15 days, and many locations per request. A plan's weather is a few HTTP calls, not hundreds.
- **Generated detours:** ORS only offers alternatives under ~100 km. Longer trips get detours through a waypoint pushed sideways from the midpoint. A detour is dropped if it is absurdly long, duplicates a kept route, or mostly rides a kept route with a small wiggle (over 80% shared corridor).
- **The slider never refetches:** the response carries all 49 hourly risk levels per heatmap cell. Moving the slider changes one paint expression, and only when the whole hour changes, so playback stays at 60 fps.
- **Server-only key, cached and throttled:** every plan spends third-party quota, so plans are cached by input, forecasts and geocodes are cached separately, and each client is rate-limited.
- **Ranking is explainable:** the reason line names the first criterion that separates the winner from each other route, in the brief's order.

With more time: hours-of-service breaks in the ETAs, Redis instead of the in-process cache so it can scale beyond one worker, and showing times in each checkpoint's own time zone. Times are currently shown in the viewer's zone.

## Security

- **API key:** the ORS key lives only in the backend environment (`.env` locally, Railway's env vars when deployed). The browser never calls ORS, and the key never appears in the frontend bundle or in any API response. `.env` is gitignored.
- **Abuse:** every plan spends third-party quota, so the API is rate-limited per client IP: 12 plans a minute and 90 geocode lookups a minute. On Railway, the client IP comes from the `X-Real-IP` header that Railway's edge sets; `X-Forwarded-For` ends in a different edge node per request, so it can't be used.
- **Input:** request bodies are limited to 16 KB. All input is validated: coordinates, load between 0 and 200,000 lb, interval limited to 10, 25 or 50, and origin must differ from destination. Invalid input, including dates outside the forecast range, gets a 400. Upstream errors and timeouts come back as clean 502 messages.
- **Production settings:** `DEBUG` is off unless explicitly enabled, and the app refuses to start without `DJANGO_SECRET_KEY`. CORS allows only the exact frontend origins configured; there are no wildcards. The API redirects to HTTPS, sends HSTS, nosniff and `X-Frame-Options: DENY`, and allows only GET, POST and OPTIONS.
- **Warnings that don't apply:** `manage.py check --deploy` gives three. W003 asks for CSRF middleware, but the API has no cookies or sessions. W005 and W021 are HSTS subdomain/preload settings for a domain we'd own, but the API runs on `up.railway.app`.
- **Frontend:** the only raw HTML, the checkpoint popup, escapes every value it inserts.

## Run locally

```bash
# API (Python 3.12+)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                   # then paste a free key from openrouteservice.org
python manage.py runserver

# Web
cd frontend
npm install
npm run dev                              # http://localhost:5173, proxies /api to :8000
```

Tests: `cd backend && pytest`

## Deploy

Both apps run on Railway as two services in one project, each deployed from this GitHub repo. A push to `main` redeploys both.

- **API:** root directory `backend`. `backend/railway.json` sets the gunicorn start command and the `/api/health/` health check. Set `ORS_API_KEY`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` (the API hostname plus `healthcheck.railway.app`) and `CORS_ALLOWED_ORIGINS` (the web URL).
- **Web:** root directory `frontend`, built by Vite and served as a static site. Set `VITE_API_URL` to the API URL; it is read at build time.

## Layout

```
backend/routing/services/
  risk.py        rule table + load rules
  geo.py         distances, per-vertex ETA, checkpoint sampling
  ors.py         geocoding, truck routing, alternative generation
  weather.py     batched Open-Meteo client with caching
  recommend.py   scoring, ranking, explanation
  planner.py     ties it together; builds the corridor heatmap
backend/routing/tests/test_logic.py
frontend/src/components/  TripForm, PlaceInput, RouteList, MapView, ForecastSlider
```

## Limits and assumptions

- **Forecast horizon:** about 15 days. A trip whose arrival falls past that is rejected with a clear message.
- **ETAs:** these are pure drive time from ORS. Rest breaks and hours-of-service rules aren't modelled.
- **Heatmap grid:** cells are on a 0.5° grid (about 35 mi), capped at 150 cells. This keeps the response small (about 20 KB gzipped for a 1,000-mile trip) and stays well inside Open-Meteo's free per-minute limit. Checkpoints are sampled more finely than the heatmap.
- **Caching:** in-process, in a single gunicorn worker with 8 threads, so every request shares one cache. Whole plans are kept 10 minutes, forecasts 30 minutes, geocodes 24 hours.
- **Times:** shown in the viewer's browser time zone and labelled as such.
- **Hosting:** Railway Free in US East. Idle services sleep, so the first request after a quiet spell takes a few extra seconds.
- **Open-Meteo free tier:** it allows about 600 locations a minute, shared across all users of the deployed app. A plan uses roughly 150–300, and recent forecasts are cached. Several large new trips within one minute can hit the limit; the app then says to try again in a minute.
