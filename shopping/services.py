"""Logika daftar belanja yang dipakai halaman web dan REST API (Flutter)."""

import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from pantry.models import PantryItem

from .models import ShoppingItem

# Perkiraan kedaluwarsa untuk bahan yang baru dibeli, bisa diedit di Pantry
DEFAULT_SHELF_LIFE_DAYS = 7
QUANTITY_MAX_LENGTH = ShoppingItem._meta.get_field("quantity").max_length

_QUANTITY_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(.*)$")


class QuantityTooLong(ValueError):
    """Jumlah hasil penggabungan melebihi panjang kolom `quantity`."""


def clean_text(value):
    """'  tempe   goreng ' -> 'tempe goreng'."""
    return re.sub(r"\s+", " ", value or "").strip()


def _parse_quantity(text):
    """'2 botol' -> (Decimal('2'), 'botol'), '' -> (Decimal('1'), ''),
    'yang pedas' -> None (catatan, bukan angka)."""
    if not text:
        return Decimal("1"), ""
    match = _QUANTITY_RE.match(text)
    if not match:
        return None
    try:
        amount = Decimal(match.group(1).replace(",", "."))
    except InvalidOperation:
        return None
    return amount, match.group(2)


def _format_amount(amount, use_comma):
    text = f"{amount.normalize():f}"
    return text.replace(".", ",") if use_comma else text


def merge_quantity(old, new):
    """Gabungkan jumlah barang yang sama.

    - '1 botol' + '2 Botol' -> '3 botol' (satuan sama, huruf besar/kecil bebas)
    - ''        + ''        -> '2'       (tanpa jumlah dihitung 1)
    - ''        + '2 papan' -> '3 papan'
    - '1 kg'    + '500 gr'  -> '1 kg + 500 gr' (satuan beda, tidak dijumlah)
    """
    old, new = clean_text(old), clean_text(new)
    old_parsed, new_parsed = _parse_quantity(old), _parse_quantity(new)

    if old_parsed and new_parsed:
        old_amount, old_unit = old_parsed
        new_amount, new_unit = new_parsed
        # Kalau salah satu tidak punya satuan, ikut satuan yang lain
        unit = old_unit or new_unit
        if not old_unit or not new_unit or old_unit.casefold() == new_unit.casefold():
            total = _format_amount(old_amount + new_amount, "," in old or "," in new)
            merged = f"{total} {unit}".strip()
        else:
            merged = f"{old} + {new}"
    else:
        merged = " + ".join(part for part in (old, new) if part)

    if len(merged) > QUANTITY_MAX_LENGTH:
        raise QuantityTooLong(
            f"Jumlah gabungan terlalu panjang (maks. {QUANTITY_MAX_LENGTH} karakter)."
        )
    return merged


def add_or_merge(user, name, quantity=""):
    """Tambah barang, atau tambahkan jumlahnya kalau barang itu sudah ada.

    Nama dibandingkan tanpa melihat huruf besar/kecil, jadi 'tahu', 'Tahu',
    dan 'TAHU' dianggap barang yang sama. Hanya barang yang belum dibeli
    yang digabung: barang yang sudah dicoret sudah dibeli, jadi tambahan
    baru dicatat sebagai barang terpisah yang perlu dibeli lagi.

    Mengembalikan (item, merged). Bisa melempar QuantityTooLong.
    """
    name, quantity = clean_text(name), clean_text(quantity)
    with transaction.atomic():
        existing = (
            ShoppingItem.objects.select_for_update()
            .filter(user=user, is_purchased=False, name__iexact=name)
            .order_by("created_at")
            .first()
        )
        if existing is None:
            item = ShoppingItem.objects.create(user=user, name=name, quantity=quantity)
            return item, False

        existing.quantity = merge_quantity(existing.quantity, quantity)
        existing.save(update_fields=["quantity", "updated_at"])
        return existing, True


def transfer_purchased_to_pantry(user):
    """Pindahkan semua barang yang sudah dicoret ke Pantry Tracker.

    Mengembalikan daftar ID barang yang dipindahkan (kosong kalau tidak ada).
    """
    with transaction.atomic():
        purchased = list(
            ShoppingItem.objects.select_for_update().filter(user=user, is_purchased=True)
        )
        if not purchased:
            return []

        expiry = timezone.localdate() + timedelta(days=DEFAULT_SHELF_LIFE_DAYS)
        pantry_items = []
        for item in purchased:
            amount, unit = item.pantry_quantity()
            pantry_items.append(
                PantryItem(
                    user=user,
                    name=item.name,
                    quantity=amount,
                    unit=unit,
                    expiry_date=expiry,
                )
            )

        moved_ids = [item.pk for item in purchased]
        PantryItem.objects.bulk_create(pantry_items)
        ShoppingItem.objects.filter(pk__in=moved_ids).delete()
    return moved_ids
