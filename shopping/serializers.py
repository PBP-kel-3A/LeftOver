from rest_framework import serializers

from .models import ShoppingItem
from .services import clean_text


class ShoppingItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShoppingItem
        fields = ["id", "name", "quantity", "is_purchased", "created_at", "updated_at"]
        read_only_fields = ["id", "is_purchased", "created_at", "updated_at"]
        extra_kwargs = {
            "name": {"error_messages": {"blank": "Nama bahan wajib diisi.",
                                        "required": "Nama bahan wajib diisi."}},
            "quantity": {"required": False, "allow_blank": True},
        }

    def validate_name(self, value):
        name = clean_text(value)
        if not name:
            raise serializers.ValidationError("Nama bahan wajib diisi.")
        return name

    def validate_quantity(self, value):
        return clean_text(value)
