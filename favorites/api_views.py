from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Favorite
from .serializers import FavoriteNoteSerializer, FavoriteSerializer


def _user_favorites(user):
    return (
        Favorite.objects.filter(user=user)
        .select_related("recipe")
        .annotate(
            avg_rating=Avg("recipe__reviews__rating"),
            review_count=Count("recipe__reviews", distinct=True),
        )
    )


@api_view(["GET", "POST"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def favorite_api_list(request):
    if request.method == "GET":
        favorites = _user_favorites(request.user)

        search = request.query_params.get("search", "").strip()
        if search:
            favorites = favorites.filter(
                Q(recipe__name__icontains=search)
                | Q(recipe__category__icontains=search)
            )

        category = request.query_params.get("category", "").strip()
        if category:
            favorites = favorites.filter(recipe__category__iexact=category)

        serializer = FavoriteSerializer(favorites, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    serializer = FavoriteSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    recipe = serializer.validated_data["recipe"]
    favorite, created = Favorite.objects.get_or_create(
        user=request.user,
        recipe=recipe,
        defaults={
            "personal_note": serializer.validated_data.get("personal_note", "")
        },
    )
    favorite = _user_favorites(request.user).get(pk=favorite.pk)
    response_serializer = FavoriteSerializer(favorite)
    response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return Response(response_serializer.data, status=response_status)


@api_view(["GET", "PATCH", "DELETE"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def favorite_api_detail(request, pk):
    favorite = get_object_or_404(_user_favorites(request.user), pk=pk)

    if request.method == "GET":
        return Response(FavoriteSerializer(favorite).data, status=status.HTTP_200_OK)

    if request.method == "PATCH":
        serializer = FavoriteNoteSerializer(
            favorite,
            data=request.data,
            partial=True,
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer.save()
        favorite = _user_favorites(request.user).get(pk=favorite.pk)
        return Response(FavoriteSerializer(favorite).data, status=status.HTTP_200_OK)

    favorite.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
