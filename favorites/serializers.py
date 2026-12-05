from rest_framework import serializers

from recipes.models import Recipe

from .models import Favorite


class FavoriteRecipeSerializer(serializers.ModelSerializer):
    """Recipe fields needed by the Favorites page."""

    class Meta:
        model = Recipe
        fields = ["id", "name", "category", "image_url"]
        read_only_fields = fields


class FavoriteSerializer(serializers.ModelSerializer):
    recipe = FavoriteRecipeSerializer(read_only=True)
    recipe_id = serializers.PrimaryKeyRelatedField(
        source="recipe",
        queryset=Recipe.objects.all(),
        write_only=True,
    )
    avg_rating = serializers.FloatField(read_only=True, allow_null=True)
    review_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Favorite
        fields = [
            "id",
            "recipe",
            "recipe_id",
            "personal_note",
            "created_at",
            "avg_rating",
            "review_count",
        ]
        read_only_fields = ["id", "created_at", "avg_rating", "review_count"]


class FavoriteNoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Favorite
        fields = ["personal_note"]
