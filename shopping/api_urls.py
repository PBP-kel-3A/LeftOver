from django.urls import path

from . import api_views

urlpatterns = [
    path("shopping/", api_views.shopping_api_list, name="shopping_api_list"),
    path("shopping/summary/", api_views.shopping_api_summary, name="shopping_api_summary"),
    path("shopping/transfer/", api_views.shopping_api_transfer, name="shopping_api_transfer"),
    path("shopping/<int:pk>/", api_views.shopping_api_detail, name="shopping_api_detail"),
    path("shopping/<int:pk>/toggle/", api_views.shopping_api_toggle, name="shopping_api_toggle"),
    path("shopping/<int:pk>/delete/", api_views.shopping_api_delete, name="shopping_api_delete"),
]
