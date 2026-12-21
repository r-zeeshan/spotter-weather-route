from rest_framework.throttling import ScopedRateThrottle


class ClientIPThrottle(ScopedRateThrottle):
    """Per-client throttle behind Railway's edge.

    Railway's edge sets X-Real-IP to the connecting client's address, while
    X-Forwarded-For ends in whichever edge node relayed the request, which
    changes between requests. Locally there is no proxy, so fall back to
    DRF's default (REMOTE_ADDR / X-Forwarded-For).
    """

    def get_ident(self, request):
        return request.META.get("HTTP_X_REAL_IP") or super().get_ident(request)
