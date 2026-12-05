from rest_framework import serializers
from .models import Review, ReviewImage


class ReviewImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReviewImage
        fields = ['id', 'image']


class ReviewSerializer(serializers.ModelSerializer):
    rating = serializers.IntegerField(min_value=1, max_value=5, required=True)
    username = serializers.CharField(source='user.username', read_only=True)
    images = ReviewImageSerializer(many=True, read_only=True)
    time_ago = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = [
            'id',
            'recipe',
            'user',
            'username',
            'rating',
            'comment',
            'images',
            'is_edited',
            'created_at',
            'updated_at',
            'time_ago',
        ]
        read_only_fields = ['id', 'user', 'is_edited', 'created_at', 'updated_at']

    def validate_recipe(self, value):
        if self.instance is not None and value.pk != self.instance.recipe_id:
            raise serializers.ValidationError('Recipe cannot be changed.')
        return value

    def get_time_ago(self, obj):
        return obj.get_time_ago()