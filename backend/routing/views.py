import hashlib
import json
from datetime import timezone

from django.core.cache import cache
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .services.ors import RoutingError, geocode
from .services.planner import build_plan
from .services.weather import ForecastRangeError, WeatherError

PLAN_CACHE_SECONDS = 10 * 60  # forecasts refresh hourly; 10 min keeps plans fresh


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField(required=False, allow_blank=True, max_length=200)
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)


class PlanRequestSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure = serializers.DateTimeField(default_timezone=timezone.utc)
    load_lbs = serializers.FloatField(min_value=0, max_value=200_000)
    interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)
    # "storm" overlays a synthetic storm on the real forecast (see services/storm.py).
    scenario = serializers.ChoiceField(choices=["live", "storm"], default="live")

    def validate(self, data):
        o, d = data["origin"], data["destination"]
        if abs(o["lat"] - d["lat"]) < 1e-3 and abs(o["lon"] - d["lon"]) < 1e-3:
            raise serializers.ValidationError("Origin and destination are the same place.")
        return data


class HealthView(APIView):
    def get(self, request):
        return Response({"ok": True})


class GeocodeView(APIView):
    throttle_scope = "geocode"

    def get(self, request):
        q = request.query_params.get("q", "").strip()[:120]
        if len(q) < 2:
            return Response([])
        try:
            # Place names don't change: let the browser reuse answers for a day.
            return Response(geocode(q), headers={"Cache-Control": "public, max-age=86400"})
        except RoutingError as e:
            return Response({"detail": str(e)}, status=status.HTTP_502_BAD_GATEWAY)


class PlanView(APIView):
    throttle_scope = "plan"

    def post(self, request):
        ser = PlanRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data

        # Identical requests (same places, minute, load, interval) reuse the plan.
        fingerprint = json.dumps(
            [
                round(v["origin"]["lat"], 4), round(v["origin"]["lon"], 4),
                round(v["destination"]["lat"], 4), round(v["destination"]["lon"], 4),
                v["departure"].strftime("%Y%m%d%H%M"), v["load_lbs"], v["interval_miles"], v["scenario"],
            ]
        )
        key = "plan:" + hashlib.sha256(fingerprint.encode()).hexdigest()
        if (hit := cache.get(key)) is not None:
            return Response(hit)

        try:
            plan = build_plan(v["origin"], v["destination"], v["departure"], v["load_lbs"], float(v["interval_miles"]), v["scenario"])
        except ForecastRangeError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except (RoutingError, WeatherError) as e:
            return Response({"detail": str(e)}, status=status.HTTP_502_BAD_GATEWAY)
        cache.set(key, plan, PLAN_CACHE_SECONDS)
        return Response(plan)
