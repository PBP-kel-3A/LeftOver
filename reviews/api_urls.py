from django.urls import path
from . import api_views

urlpatterns = [
    path("reviews/", api_views.review_api_list, name="review_api_list"),
    path("reviews/<int:pk>/", api_views.review_api_detail, name="review_api_detail"),
    path("reviews/<int:pk>/edit/", api_views.review_api_edit, name="review_api_edit"),
    path("reviews/<int:pk>/delete/", api_views.review_api_delete, name="review_api_delete"),
]