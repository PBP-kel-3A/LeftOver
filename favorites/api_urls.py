from django.urls import path

from . import api_views

app_name = "favorites_api"

urlpatterns = [
    path("favorites/", api_views.favorite_api_list, name="favorite_api_list"),
    path(
        "favorites/<int:pk>/",
        api_views.favorite_api_detail,
        name="favorite_api_detail",
    ),
]
