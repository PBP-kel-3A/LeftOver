from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import (
    BasicAuthentication,
    SessionAuthentication,
    TokenAuthentication,
)
from rest_framework.decorators import api_view, authentication_classes
from rest_framework.response import Response

from .models import ShoppingItem
from .serializers import ShoppingItemSerializer
from .services import QuantityTooLong, add_or_merge, transfer_purchased_to_pantry

# Flutter mengirim header "Authorization: Token <key>" (lihat main.api_views
# login_api). Session & Basic tetap ada untuk browsable API / pengujian.
API_AUTHENTICATION = [TokenAuthentication, SessionAuthentication, BasicAuthentication]


def _unauthorized():
    return Response(
        {"error": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED
    )


def _first_error(errors):
    for messages in errors.values():
        if messages:
            return str(messages[0])
    return "Data tidak valid."


@api_view(["GET", "POST"])
@authentication_classes(API_AUTHENTICATION)
def shopping_api_list(request):
    """GET: daftar belanja milik user (?status=pending|purchased).
    POST: tambah barang; nama yang sudah ada (huruf besar/kecil bebas)
    menambah jumlah barang lama, bukan membuat barang baru."""
    if not request.user.is_authenticated:
        return _unauthorized()

    if request.method == "GET":
        items = ShoppingItem.objects.filter(user=request.user)
        item_status = request.query_params.get("status")
        if item_status == "pending":
            items = items.filter(is_purchased=False)
        elif item_status == "purchased":
            items = items.filter(is_purchased=True)
        return Response(ShoppingItemSerializer(items, many=True).data)

    serializer = ShoppingItemSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {"error": _first_error(serializer.errors)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        item, merged = add_or_merge(
            request.user,
            serializer.validated_data["name"],
            serializer.validated_data.get("quantity", ""),
        )
    except QuantityTooLong as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    return Response(
        {"merged": merged, "item": ShoppingItemSerializer(item).data},
        status=status.HTTP_200_OK if merged else status.HTTP_201_CREATED,
    )


@api_view(["GET"])
@authentication_classes(API_AUTHENTICATION)
def shopping_api_summary(request):
    """Jumlah barang total, belum dibeli, dan sudah dibeli."""
    if not request.user.is_authenticated:
        return _unauthorized()

    items = ShoppingItem.objects.filter(user=request.user)
    total = items.count()
    purchased = items.filter(is_purchased=True).count()
    return Response({"total": total, "pending": total - purchased, "purchased": purchased})


@api_view(["GET", "DELETE"])
@authentication_classes(API_AUTHENTICATION)
def shopping_api_detail(request, pk):
    if not request.user.is_authenticated:
        return _unauthorized()

    # user=request.user supaya user tidak bisa melihat/menghapus barang orang lain
    item = get_object_or_404(ShoppingItem, pk=pk, user=request.user)
    if request.method == "DELETE":
        item.delete()
        return Response({"id": pk}, status=status.HTTP_200_OK)
    return Response(ShoppingItemSerializer(item).data)


@api_view(["POST"])
@authentication_classes(API_AUTHENTICATION)
def shopping_api_toggle(request, pk):
    """Centang / batal centang 'Sudah Dibeli'."""
    if not request.user.is_authenticated:
        return _unauthorized()

    item = get_object_or_404(ShoppingItem, pk=pk, user=request.user)
    item.is_purchased = not item.is_purchased
    item.save(update_fields=["is_purchased", "updated_at"])
    return Response(ShoppingItemSerializer(item).data)


@api_view(["POST"])
@authentication_classes(API_AUTHENTICATION)
def shopping_api_delete(request, pk):
    """Versi POST dari DELETE, dipakai Flutter."""
    if not request.user.is_authenticated:
        return _unauthorized()

    item = get_object_or_404(ShoppingItem, pk=pk, user=request.user)
    item.delete()
    return Response({"id": pk}, status=status.HTTP_200_OK)


@api_view(["POST"])
@authentication_classes(API_AUTHENTICATION)
def shopping_api_transfer(request):
    """Pindahkan semua barang yang sudah dicoret ke Pantry Tracker."""
    if not request.user.is_authenticated:
        return _unauthorized()

    moved_ids = transfer_purchased_to_pantry(request.user)
    if not moved_ids:
        return Response(
            {"error": "Belum ada barang yang dicoret."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return Response({"moved_ids": moved_ids, "count": len(moved_ids)})
