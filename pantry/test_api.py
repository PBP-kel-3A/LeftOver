"""Tes REST API pantry yang dipakai aplikasi Flutter (/api/pantry/...)."""
import base64
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token

from recipes.models import Ingredient, Recipe, RecipeIngredient

from .models import PantryItem


def _offline(*args, **kwargs):
    raise requests.ConnectionError("tes tidak boleh memanggil TheMealDB")


offline_catalog = mock.patch("requests.get", new=_offline)

LIST_URL = "/api/pantry/"


class PantryApiTestCase(TestCase):
    def setUp(self):
        # Daftar bahan TheMealDB disimpan di cache; jangan bawa sisa dari tes lain.
        cache.clear()
        self.today = timezone.localdate()
        self.alice = User.objects.create_user("alice", password="pw-alice-1")
        self.bob = User.objects.create_user("bob", password="pw-bob-1")
        # Seperti aplikasi Flutter: header "Authorization: Token <key>"
        self.client = self.token_client(self.alice)

    @staticmethod
    def token_client(user):
        token, _ = Token.objects.get_or_create(user=user)
        return Client(
            enforce_csrf_checks=True, HTTP_AUTHORIZATION=f"Token {token.key}"
        )

    def post_json(self, url, data, client=None):
        return (client or self.client).post(
            url, json.dumps(data), content_type="application/json"
        )

    def patch_json(self, url, data, client=None):
        return (client or self.client).patch(
            url, json.dumps(data), content_type="application/json"
        )

    def payload(self, **overrides):
        data = {
            "name": "Eggs",
            "quantity": "2",
            "unit": "pcs",
            "storage": "chiller",
            "expiry_date": (self.today + timedelta(days=3)).isoformat(),
        }
        data.update(overrides)
        return data

    def make_item(self, user=None, name="Eggs", days=3, **kwargs):
        return PantryItem.objects.create(
            user=user or self.alice,
            name=name,
            quantity=kwargs.pop("quantity", Decimal("2")),
            unit=kwargs.pop("unit", "pcs"),
            expiry_date=self.today + timedelta(days=days),
            **kwargs,
        )


class AuthTests(PantryApiTestCase):
    def test_anonymous_gets_401_everywhere(self):
        item = self.make_item()
        anon = Client()
        for url in [
            LIST_URL,
            f"{LIST_URL}summary/",
            f"{LIST_URL}find-recipes/",
            f"{LIST_URL}{item.pk}/",
        ]:
            with self.subTest(url=url):
                self.assertEqual(anon.get(url).status_code, 401)
        detail = f"{LIST_URL}{item.pk}/"
        self.assertEqual(self.post_json(LIST_URL, {}, anon).status_code, 401)
        self.assertEqual(self.patch_json(detail, {}, anon).status_code, 401)
        self.assertEqual(anon.delete(detail).status_code, 401)
        self.assertTrue(PantryItem.objects.filter(pk=item.pk).exists())

    def test_invalid_token_gets_401(self):
        bad = Client(HTTP_AUTHORIZATION="Token not-a-real-token")
        self.assertEqual(bad.get(LIST_URL).status_code, 401)

    def test_token_post_needs_no_csrf(self):
        response = self.post_json(LIST_URL, self.payload())
        self.assertEqual(response.status_code, 201)

    def test_deleted_token_stops_working(self):
        Token.objects.filter(user=self.alice).delete()
        self.assertEqual(self.client.get(LIST_URL).status_code, 401)

    def test_basic_auth(self):
        self.make_item(user=self.bob, name="Milk")
        header = "Basic " + base64.b64encode(b"bob:pw-bob-1").decode()
        response = Client().get(LIST_URL, HTTP_AUTHORIZATION=header)
        self.assertEqual([i["name"] for i in response.json()], ["Milk"])


class OwnershipTests(PantryApiTestCase):
    def test_cannot_touch_other_users_item(self):
        bob_item = self.make_item(user=self.bob, name="Milk")
        url = f"{LIST_URL}{bob_item.pk}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.patch_json(url, {"name": "Hacked"}).status_code, 404
        )
        self.assertEqual(self.client.delete(url).status_code, 404)
        bob_item.refresh_from_db()
        self.assertEqual(bob_item.name, "Milk")

    def test_list_and_summary_only_show_own_items(self):
        self.make_item(name="Eggs")
        self.make_item(user=self.bob, name="Milk", days=1)
        names = [i["name"] for i in self.client.get(LIST_URL).json()]
        self.assertEqual(names, ["Eggs"])
        summary = self.client.get(f"{LIST_URL}summary/").json()
        self.assertEqual(summary["total_items"], 1)

    def test_user_field_in_body_is_ignored(self):
        response = self.post_json(LIST_URL, self.payload(user=self.bob.pk))
        self.assertEqual(response.status_code, 201)
        item = PantryItem.objects.get(pk=response.json()["id"])
        self.assertEqual(item.user, self.alice)

    def test_find_recipes_ignores_other_users_ids(self):
        bob_item = self.make_item(user=self.bob, name="Milk")
        response = self.client.get(
            f"{LIST_URL}find-recipes/?items={bob_item.pk}"
        )
        self.assertEqual(response.json()["keywords"], [])


class CreateValidationTests(PantryApiTestCase):
    def assert_rejected(self, field, **overrides):
        response = self.post_json(LIST_URL, self.payload(**overrides))
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn(field, response.json())

    def test_invalid_values_are_rejected(self):
        cases = [
            ("name", {"name": "   "}),
            ("name", {"name": "a" * 101}),
            ("quantity", {"quantity": "0"}),
            ("quantity", {"quantity": "-1"}),
            ("quantity", {"quantity": "abc"}),
            ("quantity", {"quantity": "1.234"}),
            ("quantity", {"quantity": "1000000"}),
            ("unit", {"unit": "cup"}),
            ("storage", {"storage": "garage"}),
            ("category", {"category": "meat"}),
            ("expiry_date", {"expiry_date": "05/12/2026"}),
        ]
        for field, overrides in cases:
            with self.subTest(overrides=overrides):
                self.assert_rejected(field, **overrides)
        self.assertFalse(PantryItem.objects.exists())

    def test_blank_name_message_matches_web_form(self):
        response = self.post_json(LIST_URL, self.payload(name="   "))
        self.assertEqual(response.json()["name"], ["Ingredient name is required."])

    def test_missing_fields(self):
        response = self.post_json(LIST_URL, {})
        self.assertEqual(
            set(response.json()), {"name", "quantity", "expiry_date"}
        )

    def test_name_whitespace_is_tidied(self):
        response = self.post_json(LIST_URL, self.payload(name="  fresh   eggs "))
        self.assertEqual(response.json()["name"], "fresh eggs")

    def test_category_defaults_to_other_when_missing_or_blank(self):
        for overrides in [{}, {"category": ""}]:
            with self.subTest(overrides=overrides):
                response = self.post_json(LIST_URL, self.payload(**overrides))
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json()["category"], "other")

    def test_boundary_quantity(self):
        response = self.post_json(LIST_URL, self.payload(quantity="999999.99"))
        self.assertEqual(response.status_code, 201)
        response = self.post_json(LIST_URL, self.payload(quantity="0.01"))
        self.assertEqual(response.json()["quantity_display"], "0.01")

    def test_read_only_fields_are_ignored(self):
        response = self.post_json(
            LIST_URL, self.payload(days_left=999, status="safe")
        )
        self.assertEqual(response.json()["days_left"], 3)

    def test_already_expired_item_can_be_logged(self):
        response = self.post_json(
            LIST_URL,
            self.payload(expiry_date=(self.today - timedelta(days=2)).isoformat()),
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["is_expired"])

    def test_malformed_json(self):
        response = self.client.post(
            LIST_URL, "not json", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)


class EditDeleteTests(PantryApiTestCase):
    def test_partial_edit(self):
        item = self.make_item(category="protein")
        response = self.patch_json(f"{LIST_URL}{item.pk}/", {"quantity": "5"})
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("5"))
        self.assertEqual(item.category, "protein")

    def test_full_edit_with_put(self):
        item = self.make_item()
        response = self.client.put(
            f"{LIST_URL}{item.pk}/",
            json.dumps(self.payload(name="Duck Eggs", quantity="6")),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.name, "Duck Eggs")

    def test_blank_category_keeps_old_one(self):
        item = self.make_item(category="protein")
        response = self.patch_json(f"{LIST_URL}{item.pk}/", {"category": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["category"], "protein")

    def test_invalid_edit_changes_nothing(self):
        item = self.make_item()
        response = self.patch_json(f"{LIST_URL}{item.pk}/", {"quantity": "0"})
        self.assertEqual(response.status_code, 400)
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("2"))

    def test_post_on_detail_not_allowed(self):
        item = self.make_item()
        self.assertEqual(
            self.post_json(f"{LIST_URL}{item.pk}/", {}).status_code, 405
        )

    def test_delete_twice(self):
        item = self.make_item()
        url = f"{LIST_URL}{item.pk}/"
        self.assertIn(self.client.delete(url).status_code, (200, 204))
        self.assertEqual(self.client.delete(url).status_code, 404)


class ListSummaryTests(PantryApiTestCase):
    def test_search_category_and_sort(self):
        self.make_item(name="Carrot", days=5, category="vegetables")
        self.make_item(name="Beef", days=1, category="protein")
        self.make_item(name="Apple", days=9, category="fruits")

        def names(query):
            return [i["name"] for i in self.client.get(LIST_URL + query).json()]

        self.assertEqual(names(""), ["Beef", "Carrot", "Apple"])
        self.assertEqual(names("?sort=name"), ["Apple", "Beef", "Carrot"])
        self.assertEqual(names("?sort=zzz"), ["Beef", "Carrot", "Apple"])
        self.assertEqual(names("?search=AR"), ["Carrot"])
        self.assertEqual(names("?category=PROTEIN"), ["Beef"])
        self.assertEqual(names("?category=zzz"), [])
        self.assertEqual(names("?search=%25"), [])

    def test_summary_counts_expiring_within_48_hours(self):
        self.make_item(name="Today", days=0)
        self.make_item(name="Tomorrow", days=1)
        self.make_item(name="Later", days=3)
        self.make_item(name="Gone", days=-1)
        summary = self.client.get(f"{LIST_URL}summary/").json()
        self.assertEqual(summary, {"total_items": 4, "expiring_soon_count": 2})

    def test_item_expiring_today_is_not_marked_expired(self):
        self.make_item(days=0)
        item = self.client.get(LIST_URL).json()[0]
        self.assertEqual(item["status_label"], "Today")
        self.assertFalse(item["is_expired"])
        self.assertEqual(item["status_tone"], "soon")


@offline_catalog
class FindRecipesApiTests(PantryApiTestCase):
    def setUp(self):
        super().setUp()
        recipe = Recipe.objects.create(name="Omelette")
        RecipeIngredient.objects.create(
            recipe=recipe, ingredient=Ingredient.objects.create(name="Eggs")
        )

    def test_uses_non_expired_items(self):
        self.make_item(name="Eggs")
        self.make_item(name="Tulsi")
        self.make_item(name="Old eggs", days=-1)
        data = self.client.get(f"{LIST_URL}find-recipes/").json()
        self.assertEqual(data["keywords"], ["eggs"])
        self.assertEqual(data["skipped"], ["Tulsi"])

    def test_only_selected_items(self):
        self.make_item(name="Eggs")
        tulsi = self.make_item(name="Tulsi")
        data = self.client.get(f"{LIST_URL}find-recipes/?items={tulsi.pk}").json()
        self.assertEqual(data["keywords"], [])
        self.assertEqual(data["skipped"], ["Tulsi"])

    def test_all_expired_returns_empty(self):
        self.make_item(name="Eggs", days=-1)
        data = self.client.get(f"{LIST_URL}find-recipes/").json()
        self.assertEqual(
            data, {"keywords": [], "skipped": [], "catalog_empty": False}
        )

    def test_garbage_ids_are_ignored(self):
        self.make_item(name="Eggs")
        response = self.client.get(f"{LIST_URL}find-recipes/?items=abc,,-1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["keywords"], ["eggs"])


class SortOptionsTests(PantryApiTestCase):
    def test_all_web_sort_options(self):
        first = self.make_item(name="carrot", days=5)
        self.make_item(name="Beef", days=1)
        self.make_item(name="apple", days=9)
        # created_at urut sesuai pembuatan; buat "carrot" jadi yang terbaru
        PantryItem.objects.filter(pk=first.pk).update(
            created_at=timezone.now() + timedelta(minutes=1)
        )

        def names(sort):
            url = f"{LIST_URL}?sort={sort}"
            return [i["name"] for i in self.client.get(url).json()]

        self.assertEqual(names("expiry"), ["Beef", "carrot", "apple"])
        self.assertEqual(names("expiry_desc"), ["apple", "carrot", "Beef"])
        # Tidak peka huruf besar/kecil, sama seperti web
        self.assertEqual(names("name"), ["apple", "Beef", "carrot"])
        self.assertEqual(names("recent")[0], "carrot")


class IngredientNamesApiTests(PantryApiTestCase):
    URL = f"{LIST_URL}ingredient-names/"

    def setUp(self):
        super().setUp()
        cache.clear()

    def test_needs_login(self):
        self.assertEqual(Client().get(self.URL).status_code, 401)

    @mock.patch("pantry.services.requests.get")
    def test_returns_themealdb_names_sorted(self, fake_get):
        fake_get.return_value.json.return_value = {
            "meals": [
                {"strIngredient": "Eggs"},
                {"strIngredient": "egg White"},
                {"strIngredient": " Chicken "},
                {"strIngredient": ""},
            ]
        }
        data = self.client.get(self.URL).json()
        self.assertEqual(data["names"], ["Chicken", "egg White", "Eggs"])

    @offline_catalog
    def test_falls_back_to_local_catalog(self):
        recipe = Recipe.objects.create(name="Omelette")
        RecipeIngredient.objects.create(
            recipe=recipe, ingredient=Ingredient.objects.create(name="Eggs")
        )
        data = self.client.get(self.URL).json()
        self.assertEqual(data["names"], ["Eggs"])
