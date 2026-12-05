import re

from rest_framework import serializers

from .models import PantryItem


class PantryItemSerializer(serializers.ModelSerializer):

    class Meta:
        model = PantryItem

        fields = [
            "id",
            "name",
            "category",
            "quantity",
            "unit",
            "storage",
            "expiry_date",
            "recipe_name",
            "quantity_display",
            "unit_display",
            "days_left",
            "status",
            "status_tone",
            "is_expired",
            "status_label",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "quantity_display",
            "unit_display",
            "days_left",
            "status",
            "status_tone",
            "is_expired",
            "status_label",
            "created_at",
            "updated_at",
        ]

        extra_kwargs = {
            "category": {"required": False, "allow_blank": True},
            "recipe_name": {"required": False, "allow_blank": True},
            "name": {
                "error_messages": {
                    "blank": "Ingredient name is required.",
                    "required": "Ingredient name is required.",
                }
            },
        }

    # Sama seperti PantryItemForm.clean_category: kosong -> bahan baru jadi
    # "Other", bahan yang diedit tetap memakai kategorinya yang lama.
    def validate_category(self, value):
        if value:
            return value
        if self.instance is not None:
            return self.instance.category
        return PantryItem.Category.OTHER

    # Sama seperti PantryItemForm: rapikan spasi berlebih
    def validate_name(self, value):
        name = re.sub(r"\s+", " ", value).strip()
        if not name:
            raise serializers.ValidationError("Ingredient name is required.")
        return name

    def validate_recipe_name(self, value):
        return re.sub(r"\s+", " ", value or "").strip()
