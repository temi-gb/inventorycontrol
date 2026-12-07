from django.http import JsonResponse
from django.urls import include, path

urlpatterns = [
    path("api/", include("api.urls")),
    path("healthz/", lambda request: JsonResponse({"status": "ok"})),
]
