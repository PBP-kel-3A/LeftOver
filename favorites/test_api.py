from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from recipes.models import Recipe

from .models import Favorite


User = get_user_model()


class FavoriteAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="favorite_api_user",
            password="testpass123",
        )
        self.other_user = User.objects.create_user(
            username="other_favorite_api_user",
            password="testpass123",
        )
        self.recipe = Recipe.objects.create(
            name="Test Chicken",
            category="Chicken",
            image_url="https://example.test/chicken.jpg",
        )
        self.other_recipe = Recipe.objects.create(
            name="Fried Rice",
            category="Rice",
        )
        self.list_url = reverse("favorites_api:favorite_api_list")
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

    def create_favorite(self, *, user=None, recipe=None, note=""):
        return Favorite.objects.create(
            user=user or self.user,
            recipe=recipe or self.recipe,
            personal_note=note,
        )

    def test_list_returns_only_current_users_favorites(self):
        self.create_favorite(note="Use less salt")
        self.create_favorite(user=self.other_user, recipe=self.other_recipe)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["recipe"]["name"], "Test Chicken")
        self.assertEqual(response.data[0]["personal_note"], "Use less salt")
        self.assertEqual(
            response.data[0]["recipe"]["image_url"],
            "https://example.test/chicken.jpg",
        )

    def test_list_supports_search_and_category_filters(self):
        self.create_favorite()
        self.create_favorite(recipe=self.other_recipe)

        response = self.client.get(
            self.list_url,
            {"search": "chicken", "category": "Chicken"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["recipe"]["id"], self.recipe.pk)

    def test_anonymous_user_cannot_list_or_create_favorites(self):
        self.client.credentials()

        list_response = self.client.get(self.list_url)
        create_response = self.client.post(
            self.list_url,
            {"recipe_id": self.recipe.pk},
            format="json",
        )

        self.assertEqual(list_response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(create_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_favorite_assigns_current_user(self):
        response = self.client.post(
            self.list_url,
            {"recipe_id": self.recipe.pk, "personal_note": "More chili"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["recipe"]["id"], self.recipe.pk)
        self.assertEqual(response.data["personal_note"], "More chili")
        self.assertTrue(
            Favorite.objects.filter(user=self.user, recipe=self.recipe).exists()
        )

    def test_duplicate_create_returns_existing_favorite(self):
        favorite = self.create_favorite(note="Original note")

        response = self.client.post(
            self.list_url,
            {"recipe_id": self.recipe.pk, "personal_note": "Replacement note"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], favorite.pk)
        self.assertEqual(response.data["personal_note"], "Original note")
        self.assertEqual(Favorite.objects.filter(user=self.user).count(), 1)

    def test_create_rejects_unknown_recipe(self):
        response = self.client.post(
            self.list_url,
            {"recipe_id": 99999},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("recipe_id", response.data)

    def test_patch_updates_only_owned_favorite_note(self):
        favorite = self.create_favorite(note="Old note")
        detail_url = reverse(
            "favorites_api:favorite_api_detail",
            args=[favorite.pk],
        )

        response = self.client.patch(
            detail_url,
            {"personal_note": "Updated note"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["personal_note"], "Updated note")
        favorite.refresh_from_db()
        self.assertEqual(favorite.personal_note, "Updated note")

    def test_user_cannot_read_update_or_delete_another_users_favorite(self):
        favorite = self.create_favorite(
            user=self.other_user,
            recipe=self.other_recipe,
        )
        detail_url = reverse(
            "favorites_api:favorite_api_detail",
            args=[favorite.pk],
        )

        get_response = self.client.get(detail_url)
        patch_response = self.client.patch(
            detail_url,
            {"personal_note": "Unauthorized"},
            format="json",
        )
        delete_response = self.client.delete(detail_url)

        self.assertEqual(get_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(patch_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(delete_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(Favorite.objects.filter(pk=favorite.pk).exists())

    def test_delete_removes_owned_favorite(self):
        favorite = self.create_favorite()
        detail_url = reverse(
            "favorites_api:favorite_api_detail",
            args=[favorite.pk],
        )

        response = self.client.delete(detail_url)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Favorite.objects.filter(pk=favorite.pk).exists())
