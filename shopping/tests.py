from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.authtoken.models import Token

from pantry.models import PantryItem

from .models import ShoppingItem
from .services import QuantityTooLong, merge_quantity


class PantryQuantityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("budi", password="pw12345!")

    def parse(self, text):
        return ShoppingItem(user=self.user, name="x", quantity=text).pantry_quantity()

    def test_number_and_unit(self):
        self.assertEqual(self.parse("2 botol"), (Decimal("2"), "pcs"))
        self.assertEqual(self.parse("500gr"), (Decimal("500"), "g"))
        self.assertEqual(self.parse("1,5 kg"), (Decimal("1.5"), "kg"))
        self.assertEqual(self.parse("3 siung"), (Decimal("3"), "clove"))

    def test_fallback_to_one_pcs(self):
        self.assertEqual(self.parse(""), (Decimal("1"), "pcs"))
        self.assertEqual(self.parse("yang pedas"), (Decimal("1"), "pcs"))
        self.assertEqual(self.parse("0 pcs"), (Decimal("1"), "pcs"))
        self.assertEqual(self.parse("2 mangkok"), (Decimal("2"), "pcs"))


class ShoppingViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("budi", password="pw12345!")
        self.other = User.objects.create_user("sari", password="pw12345!")
        self.client.login(username="budi", password="pw12345!")

    def make_item(self, user=None, **kwargs):
        defaults = {"name": "Kecap", "quantity": "1 botol"}
        defaults.update(kwargs)
        return ShoppingItem.objects.create(user=user or self.user, **defaults)

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse("shopping:shopping_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("main:login"), response.url)

    def test_list_shows_only_own_items_and_counts(self):
        self.make_item(name="Tempe")
        self.make_item(name="Tahu", is_purchased=True)
        self.make_item(user=self.other, name="Rahasia")

        response = self.client.get(reverse("shopping:shopping_list"))

        self.assertContains(response, "Tempe")
        self.assertContains(response, "Tahu")
        self.assertNotContains(response, "Rahasia")
        self.assertEqual(response.context["total_count"], 2)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertEqual(response.context["purchased_count"], 1)

    def test_add_item(self):
        response = self.client.post(
            reverse("shopping:shopping_add"),
            {"name": "  Tempe   goreng ", "quantity": "2 papan"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        item = ShoppingItem.objects.get(user=self.user)
        self.assertEqual(item.name, "Tempe goreng")
        self.assertEqual(item.quantity, "2 papan")
        self.assertIn("Tempe goreng", response.json()["html"])

    def test_add_item_requires_name(self):
        response = self.client.post(reverse("shopping:shopping_add"), {"name": "   "})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ShoppingItem.objects.exists())

    def test_toggle_purchased(self):
        item = self.make_item()
        url = reverse("shopping:shopping_toggle", args=[item.pk])

        self.assertTrue(self.client.post(url).json()["is_purchased"])
        self.assertFalse(self.client.post(url).json()["is_purchased"])

    def test_cannot_touch_other_users_items(self):
        item = self.make_item(user=self.other)

        toggle = self.client.post(reverse("shopping:shopping_toggle", args=[item.pk]))
        delete = self.client.post(reverse("shopping:shopping_delete", args=[item.pk]))

        self.assertEqual(toggle.status_code, 404)
        self.assertEqual(delete.status_code, 404)
        self.assertTrue(ShoppingItem.objects.filter(pk=item.pk).exists())

    def test_delete_item(self):
        item = self.make_item()

        response = self.client.post(reverse("shopping:shopping_delete", args=[item.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(ShoppingItem.objects.filter(pk=item.pk).exists())

    def test_get_not_allowed_on_actions(self):
        item = self.make_item()
        response = self.client.get(reverse("shopping:shopping_delete", args=[item.pk]))
        self.assertEqual(response.status_code, 405)

    def test_transfer_moves_only_purchased_items(self):
        bought = self.make_item(name="Telur", quantity="10 butir", is_purchased=True)
        self.make_item(name="Gula", is_purchased=False)
        self.make_item(user=self.other, name="Susu", is_purchased=True)

        response = self.client.post(reverse("shopping:transfer_to_pantry"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["moved_ids"], [bought.pk])

        pantry = PantryItem.objects.get(user=self.user)
        self.assertEqual(pantry.name, "Telur")
        self.assertEqual(pantry.quantity, Decimal("10"))
        self.assertEqual(pantry.unit, "pcs")

        # Yang sudah dipindah hilang dari daftar, sisanya tetap
        self.assertEqual(
            list(ShoppingItem.objects.filter(user=self.user).values_list("name", flat=True)),
            ["Gula"],
        )
        self.assertFalse(PantryItem.objects.filter(user=self.other).exists())

    def test_transfer_with_nothing_purchased(self):
        self.make_item(is_purchased=False)

        response = self.client.post(reverse("shopping:transfer_to_pantry"))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(PantryItem.objects.exists())


class MergeQuantityTests(TestCase):
    def test_same_unit_is_summed(self):
        self.assertEqual(merge_quantity("1 botol", "2 Botol"), "3 botol")
        self.assertEqual(merge_quantity("1,5 kg", "1 kg"), "2,5 kg")
        self.assertEqual(merge_quantity("500gr", "250 gr"), "750 gr")

    def test_missing_quantity_counts_as_one(self):
        self.assertEqual(merge_quantity("", ""), "2")
        self.assertEqual(merge_quantity("", "2 papan"), "3 papan")
        self.assertEqual(merge_quantity("2 papan", ""), "3 papan")

    def test_different_units_or_notes_are_joined(self):
        self.assertEqual(merge_quantity("1 kg", "500 gr"), "1 kg + 500 gr")
        self.assertEqual(merge_quantity("1 botol", "yang pedas"), "1 botol + yang pedas")

    def test_too_long_is_rejected(self):
        with self.assertRaises(QuantityTooLong):
            merge_quantity("a" * 30, "b" * 30)


class AddOrMergeWebTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("budi", password="pw12345!")
        self.client.login(username="budi", password="pw12345!")

    def add(self, name, quantity=""):
        return self.client.post(
            reverse("shopping:shopping_add"), {"name": name, "quantity": quantity}
        ).json()

    def test_same_name_any_case_adds_quantity(self):
        first = self.add("tahu", "1 pcs")
        second = self.add("Tahu", "2 pcs")
        third = self.add("  TAHU ", "")

        self.assertFalse(first["merged"])
        self.assertTrue(second["merged"])
        self.assertTrue(third["merged"])
        self.assertEqual(first["id"], third["id"])
        item = ShoppingItem.objects.get(user=self.user)
        self.assertEqual(item.name, "tahu")
        self.assertEqual(item.quantity, "4 pcs")

    def test_purchased_item_is_not_merged(self):
        ShoppingItem.objects.create(user=self.user, name="Tahu", is_purchased=True)

        response = self.add("tahu", "1 pcs")

        self.assertFalse(response["merged"])
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 2)

    def test_other_users_items_are_not_merged(self):
        other = User.objects.create_user("sari", password="pw12345!")
        ShoppingItem.objects.create(user=other, name="Tahu", quantity="1")

        self.assertFalse(self.add("tahu", "1")["merged"])


class ShoppingApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("budi", password="pw12345!")
        self.other = User.objects.create_user("sari", password="pw12345!")
        token = Token.objects.create(user=self.user)
        self.auth = {"HTTP_AUTHORIZATION": f"Token {token.key}"}

    def post(self, url, data=None):
        return self.client.post(
            url, data or {}, content_type="application/json", **self.auth
        )

    def test_requires_token(self):
        response = self.client.get(reverse("shopping_api_list"))
        self.assertEqual(response.status_code, 401)

    def test_list_only_own_items_with_status_filter(self):
        ShoppingItem.objects.create(user=self.user, name="Tempe")
        ShoppingItem.objects.create(user=self.user, name="Gula", is_purchased=True)
        ShoppingItem.objects.create(user=self.other, name="Rahasia")

        all_items = self.client.get(reverse("shopping_api_list"), **self.auth).json()
        pending = self.client.get(
            reverse("shopping_api_list") + "?status=pending", **self.auth
        ).json()

        self.assertEqual({item["name"] for item in all_items}, {"Tempe", "Gula"})
        self.assertEqual([item["name"] for item in pending], ["Tempe"])

    def test_add_and_merge_case_insensitive(self):
        created = self.post(reverse("shopping_api_list"), {"name": "Tahu", "quantity": "2 pcs"})
        merged = self.post(reverse("shopping_api_list"), {"name": "TAHU", "quantity": "3 pcs"})

        self.assertEqual(created.status_code, 201)
        self.assertFalse(created.json()["merged"])
        self.assertEqual(merged.status_code, 200)
        self.assertTrue(merged.json()["merged"])
        self.assertEqual(merged.json()["item"]["id"], created.json()["item"]["id"])
        self.assertEqual(merged.json()["item"]["quantity"], "5 pcs")
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 1)

    def test_add_requires_name(self):
        response = self.post(reverse("shopping_api_list"), {"name": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "Nama bahan wajib diisi.")

    def test_toggle_delete_and_ownership(self):
        item = ShoppingItem.objects.create(user=self.user, name="Kecap")
        foreign = ShoppingItem.objects.create(user=self.other, name="Susu")

        toggled = self.post(reverse("shopping_api_toggle", args=[item.pk]))
        self.assertTrue(toggled.json()["is_purchased"])
        self.assertEqual(
            self.post(reverse("shopping_api_toggle", args=[foreign.pk])).status_code, 404
        )

        deleted = self.post(reverse("shopping_api_delete", args=[item.pk]))
        self.assertEqual(deleted.json(), {"id": item.pk})
        self.assertFalse(ShoppingItem.objects.filter(pk=item.pk).exists())

    def test_summary(self):
        ShoppingItem.objects.create(user=self.user, name="Tempe")
        ShoppingItem.objects.create(user=self.user, name="Gula", is_purchased=True)

        response = self.client.get(reverse("shopping_api_summary"), **self.auth)

        self.assertEqual(response.json(), {"total": 2, "pending": 1, "purchased": 1})

    def test_transfer(self):
        bought = ShoppingItem.objects.create(
            user=self.user, name="Telur", quantity="10 butir", is_purchased=True
        )
        ShoppingItem.objects.create(user=self.user, name="Gula")

        response = self.post(reverse("shopping_api_transfer"))

        self.assertEqual(response.json(), {"moved_ids": [bought.pk], "count": 1})
        self.assertEqual(PantryItem.objects.get(user=self.user).quantity, Decimal("10"))
        self.assertEqual(self.post(reverse("shopping_api_transfer")).status_code, 400)
