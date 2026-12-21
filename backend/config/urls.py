from django.urls import path

from routing import views

urlpatterns = [
    path("api/health/", views.HealthView.as_view()),
    path("api/geocode/", views.GeocodeView.as_view()),
    path("api/plan/", views.PlanView.as_view()),
]
