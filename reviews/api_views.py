
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    parser_classes,
)
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from .models import Review, ReviewImage
from .serializers import ReviewSerializer

from rest_framework.parsers import JSONParser, MultiPartParser, FormParser

from .image_service import (
    validate_images,
    upload_images,
    cleanup_uploaded_images,
    delete_cloudinary_images,
)


@api_view(["GET", "POST"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticatedOrReadOnly])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def review_api_list(request):
    if request.method == "GET":
        reviews = (
            Review.objects
            .select_related("user", "recipe")
            .prefetch_related("images")
        )

        recipe_id = request.query_params.get("recipe")

        if recipe_id is not None:
            try:
                recipe_id = int(recipe_id)

                if not 0 < recipe_id <= 9223372036854775807:
                    raise ValueError

            except (ValueError, TypeError):
                return Response(
                    {"detail": "Invalid recipe ID."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            reviews = reviews.filter(recipe_id=recipe_id)

        serializer = ReviewSerializer(reviews, many=True)
        return Response(serializer.data)

    serializer = ReviewSerializer(data=request.data)

    if not serializer.is_valid():
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    recipe = serializer.validated_data["recipe"]

    if Review.objects.filter(
        recipe=recipe,
        user=request.user,
    ).exists():
        return Response(
            {"detail": "You have already reviewed this recipe."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    images = request.FILES.getlist("images")
    validate_images(images)

    uploaded_ids = []

    try:
        with transaction.atomic():
            review = serializer.save(user=request.user)
            upload_images(review, images, uploaded_ids)

    except IntegrityError:
        cleanup_uploaded_images(uploaded_ids)

        if Review.objects.filter(
            recipe=recipe,
            user=request.user,
        ).exists():
            return Response(
                {"detail": "You have already reviewed this recipe."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        raise

    except Exception:
        cleanup_uploaded_images(uploaded_ids)
        raise

    return Response(
        serializer.data,
        status=status.HTTP_201_CREATED,
    )


def _update_review(request, review, partial=True):
    images = request.FILES.getlist("images")
    uploaded_ids = []

    try:
        with transaction.atomic():
            review = get_object_or_404(
                Review.objects.select_for_update(),
                pk=review.pk,
            )

            serializer = ReviewSerializer(
                review,
                data=request.data,
                partial=partial,
            )
            serializer.is_valid(raise_exception=True)

            validate_images(
                images,
                existing_count=review.images.count(),
            )

            serializer.save(is_edited=True)
            upload_images(review, images, uploaded_ids)

    except Exception:
        cleanup_uploaded_images(uploaded_ids)
        raise

    return Response(serializer.data)

def _delete_review(review):
    with transaction.atomic():
        review = get_object_or_404(
            Review.objects.select_for_update(),
            pk=review.pk,
        )

        public_ids = list(
            review.images.values_list(
                "public_id", flat=True
            )
        )

        review.delete()

        transaction.on_commit(
            lambda: delete_cloudinary_images(public_ids)
        )

@api_view(["GET", "PUT", "PATCH", "DELETE"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticatedOrReadOnly])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def review_api_detail(request, pk):
    review = get_object_or_404(Review, pk=pk)

    if request.method == "GET":
        serializer = ReviewSerializer(review)
        return Response(serializer.data)

    if review.user_id != request.user.pk:
        return Response(
            {"detail": "You do not have permission to modify this review."},
            status=status.HTTP_403_FORBIDDEN,
        )

    if request.method in ["PUT", "PATCH"]:
        return _update_review(
            request,
            review,
            partial=(request.method == "PATCH"),
        )

    _delete_review(review)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticatedOrReadOnly])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def review_api_edit(request, pk):
    review = get_object_or_404(Review, pk=pk)

    if review.user_id != request.user.pk:
        return Response(
            {"detail": "You do not have permission to edit this review."},
            status=status.HTTP_403_FORBIDDEN,
        )

    return _update_review(request, review)


@api_view(["POST"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticatedOrReadOnly])
def review_api_delete(request, pk):
    review = get_object_or_404(Review, pk=pk)

    if review.user_id != request.user.pk:
        return Response(
            {"detail": "You do not have permission to delete this review."},
            status=status.HTTP_403_FORBIDDEN,
        )

    _delete_review(review)

    return Response(
        {"status": "deleted"},
        status=status.HTTP_200_OK,
    )



@api_view(["DELETE"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticatedOrReadOnly])
def review_image_delete(request, pk, image_id):
    with transaction.atomic():
        review = get_object_or_404(
            Review.objects.select_for_update(),
            pk=pk,
        )

        if review.user_id != request.user.pk:
            return Response(
                {
                    "detail": (
                        "You do not have permission "
                        "to delete this photo."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        image = get_object_or_404(
            ReviewImage,
            pk=image_id,
            review=review,
        )

        public_id = image.public_id
        image.delete()

        review.is_edited = True
        review.save(
            update_fields=["is_edited", "updated_at"]
        )

        transaction.on_commit(
            lambda: delete_cloudinary_images([public_id])
        )

    return Response(status=status.HTTP_204_NO_CONTENT)
