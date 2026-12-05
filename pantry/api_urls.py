
from django.urls import path

from . import api_views


urlpatterns = [
    path(
        "pantry/",
        api_views.pantry_api_list,
        name="pantry_api_list"
    ),

    path(
        "pantry/summary/",
        api_views.pantry_api_summary,
        name="pantry_api_summary"
    ),

    path(
        "pantry/find-recipes/",
        api_views.pantry_api_find_recipes,
        name="pantry_api_find_recipes"
    ),

    path(
        "pantry/<int:pk>/",
        api_views.pantry_api_detail,
        name="pantry_api_detail"
    ),

    # Versi POST untuk Flutter (CookieRequest tidak punya PUT/DELETE)
    path(
        "pantry/<int:pk>/edit/",
        api_views.pantry_api_edit,
        name="pantry_api_edit"
    ),

    path(
        "pantry/<int:pk>/delete/",
        api_views.pantry_api_delete,
        name="pantry_api_delete"
    ),
]
