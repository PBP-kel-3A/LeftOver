
from rest_framework.decorators import (
    api_view,
    authentication_classes,
)
from rest_framework.authentication import (
    BasicAuthentication,
    SessionAuthentication,
    TokenAuthentication,
)
from rest_framework.response import Response
from rest_framework import status

from django.utils import timezone

from .models import PantryItem
from .serializers import PantryItemSerializer
from .services import catalog_ingredient_names, resolve_recipe_keywords
from .views import DEFAULT_SORT, SORT_OPTIONS


# Flutter mengirim header "Authorization: Token <key>" (lihat main.api_views
# login_api). Session & Basic tetap ada untuk browsable API / pengujian.
API_AUTHENTICATION = [
    TokenAuthentication,
    SessionAuthentication,
    BasicAuthentication,
]


@api_view(["GET", "POST"])
@authentication_classes(API_AUTHENTICATION)
def pantry_api_list(request):

    # Pastikan user sudah login
    if not request.user.is_authenticated:
        return Response(
            {"error": "Authentication required."},
            status=status.HTTP_401_UNAUTHORIZED
        )

    # GET: Mengambil daftar pantry milik user
    if request.method == "GET":

        items = PantryItem.objects.filter(
            user=request.user
        )

        # Search berdasarkan nama bahan
        search = request.query_params.get("search")

        if search:
            items = items.filter(
                name__icontains=search
            )

        # Filter berdasarkan kategori
        category = request.query_params.get("category")

        if category:
            items = items.filter(
                category__iexact=category.strip()
            )

        # Urutan sama dengan pilihan "Sort by" di halaman web:
        # expiry, expiry_desc, name, recent. Nilai lain -> urutan default.
        sort = request.query_params.get("sort")
        if sort not in SORT_OPTIONS:
            sort = DEFAULT_SORT
        items = items.order_by(*SORT_OPTIONS[sort][1])

        serializer = PantryItemSerializer(
            items,
            many=True
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

    # POST: Menambahkan bahan baru
    elif request.method == "POST":

        serializer = PantryItemSerializer(
            data=request.data
        )

        if serializer.is_valid():
            serializer.save(user=request.user)

            return Response(
                serializer.data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@authentication_classes(API_AUTHENTICATION)
def pantry_api_detail(request, pk):

    # Pastikan user sudah login
    if not request.user.is_authenticated:
        return Response(
            {"error": "Authentication required."},
            status=status.HTTP_401_UNAUTHORIZED
        )

    # Cari item yang dimiliki oleh user
    try:
        item = PantryItem.objects.get(
            pk=pk,
            user=request.user
        )

    except PantryItem.DoesNotExist:
        return Response(
            {"error": "Pantry item not found."},
            status=status.HTTP_404_NOT_FOUND
        )

    # GET: Mengambil detail bahan
    if request.method == "GET":

        serializer = PantryItemSerializer(item)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

    # PUT/PATCH: Mengedit bahan
    elif request.method in ["PUT", "PATCH"]:

        serializer = PantryItemSerializer(
            item,
            data=request.data,
            partial=(request.method == "PATCH")
        )

        if serializer.is_valid():
            serializer.save()

            return Response(
                serializer.data,
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    # DELETE: Menghapus bahan
    elif request.method == "DELETE":

        item.delete()

        return Response(
            {"message": "Pantry item deleted successfully."},
            status=status.HTTP_200_OK
        )


def _unauthorized():
    return Response(
        {"error": "Authentication required."},
        status=status.HTTP_401_UNAUTHORIZED
    )


@api_view(["GET"])
@authentication_classes(API_AUTHENTICATION)
def pantry_api_summary(request):
    """Angka untuk kartu summary: total bahan dan yang kedaluwarsa <= 48 jam."""
    if not request.user.is_authenticated:
        return _unauthorized()

    items = PantryItem.objects.filter(user=request.user)
    return Response(
        {
            "total_items": items.count(),
            "expiring_soon_count": items.expiring_soon().count(),
        },
        status=status.HTTP_200_OK
    )


@api_view(["GET"])
@authentication_classes(API_AUTHENTICATION)
def pantry_api_find_recipes(request):
    """Ubah bahan pantry jadi kata kunci untuk filter bahan di katalog resep.

    ?items=1,2,3 -> pakai bahan itu saja; kosong -> semua bahan yang belum
    kedaluwarsa. Bahan yang sudah kedaluwarsa tidak pernah dipakai.
    """
    if not request.user.is_authenticated:
        return _unauthorized()

    items = PantryItem.objects.filter(
        user=request.user, expiry_date__gte=timezone.localdate()
    )

    raw_ids = request.query_params.get("items", "")
    selected_ids = [int(pk) for pk in raw_ids.split(",") if pk.strip().isdigit()]
    if selected_ids:
        items = items.filter(pk__in=selected_ids)

    items = list(items)
    if not items:
        return Response(
            {"keywords": [], "skipped": [], "catalog_empty": False},
            status=status.HTTP_200_OK
        )

    result = resolve_recipe_keywords(items)
    return Response(
        {
            "keywords": result.keywords,
            "skipped": result.skipped,
            "catalog_empty": result.catalog_empty,
        },
        status=status.HTTP_200_OK
    )


@api_view(["GET"])
@authentication_classes(API_AUTHENTICATION)
def pantry_api_ingredient_names(request):
    """Saran nama bahan untuk kolom "Ingredient Name" (sama dengan <datalist>
    di halaman web): daftar bahan TheMealDB (cache 24 jam), atau bahan di
    katalog resep lokal kalau TheMealDB tidak bisa dihubungi."""
    if not request.user.is_authenticated:
        return _unauthorized()

    return Response(
        {"names": catalog_ingredient_names()},
        status=status.HTTP_200_OK
    )
