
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
        "pantry/ingredient-names/",
        api_views.pantry_api_ingredient_names,
        name="pantry_api_ingredient_names"
    ),

    path(
        "pantry/<int:pk>/",
        api_views.pantry_api_detail,
        name="pantry_api_detail"
    ),
]
