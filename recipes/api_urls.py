from django.urls import path
from . import api_views
from rest_framework.authtoken.views import obtain_auth_token

urlpatterns = [
    path("auth/logout/", api_views.api_logout, name="api_logout"),
    path("recipes/", api_views.recipe_api_list, name="recipe_api_list"),
    path("recipes/<int:pk>/",api_views.recipe_api_detail,name="recipe_api_detail",),
    path("auth/token/",obtain_auth_token,name="api_login",),
]