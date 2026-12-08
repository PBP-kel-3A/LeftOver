
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile

from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from recipes.models import Recipe
from .models import Review, ReviewImage


class ReviewImageApiTests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="reviewer"
        )
        self.other = User.objects.create_user(
            username="other"
        )
        self.recipe = Recipe.objects.create(name="Soup")

        self.url = "/api/reviews/"
        self.login(self.user)

    def login(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {token.key}"
        )

    def make_image(self, name="photo.png"):
        buffer = BytesIO()

        Image.new(
            "RGB", (20, 20), color="green"
        ).save(buffer, format="PNG")

        return SimpleUploadedFile(
            name,
            buffer.getvalue(),
            content_type="image/png",
        )

    def upload_result(self, number=1):
        return {
            "public_id": f"review_photo_{number}",
            "secure_url": (
                f"https://res.cloudinary.com/demo/"
                f"image/upload/review_photo_{number}.png"
            ),
        }

    def create_review(self):
        return Review.objects.create(
            user=self.user,
            recipe=self.recipe,
            rating=4,
            comment="Good",
        )

    def post_review(self, images):
        return self.client.post(
            self.url,
            {
                "recipe": self.recipe.pk,
                "rating": 5,
                "comment": "Delicious!",
                "images": images,
            },
            format="multipart",
        )

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_create_review_with_images(self, upload):
        upload.side_effect = [
            self.upload_result(1),
            self.upload_result(2),
        ]

        response = self.post_review([
            self.make_image("first.png"),
            self.make_image("second.png"),
        ])

        self.assertEqual(
            response.status_code, 201, response.data
        )
        self.assertEqual(Review.objects.count(), 1)
        self.assertEqual(ReviewImage.objects.count(), 2)
        self.assertEqual(len(response.data["images"]), 2)
        self.assertEqual(upload.call_count, 2)

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_reject_more_than_three_images(self, upload):
        response = self.post_review([
            self.make_image(f"photo{i}.png")
            for i in range(4)
        ])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Review.objects.count(), 0)
        upload.assert_not_called()

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_reject_oversized_image(self, upload):
        image = SimpleUploadedFile(
            "large.png",
            b"x" * (2 * 1024 * 1024 + 1),
            content_type="image/png",
        )

        response = self.post_review([image])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Review.objects.count(), 0)
        upload.assert_not_called()

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_reject_invalid_image(self, upload):
        image = SimpleUploadedFile(
            "fake.png",
            b"This is not an image",
            content_type="image/png",
        )

        response = self.post_review([image])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Review.objects.count(), 0)
        upload.assert_not_called()

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_edit_review_add_image(self, upload):
        review = self.create_review()

        ReviewImage.objects.create(
            review=review,
            image=self.upload_result(1)["secure_url"],
        )

        upload.return_value = self.upload_result(2)

        response = self.client.patch(
            f"{self.url}{review.pk}/",
            {
                "rating": 5,
                "images": [self.make_image()],
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        review.refresh_from_db()

        self.assertEqual(review.rating, 5)
        self.assertTrue(review.is_edited)
        self.assertEqual(review.images.count(), 2)
        self.assertEqual(len(response.data["images"]), 2)

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_edit_cannot_exceed_image_limit(self, upload):
        review = self.create_review()

        for i in range(3):
            ReviewImage.objects.create(
                review=review,
                image=self.upload_result(i)["secure_url"],
            )

        response = self.client.patch(
            f"{self.url}{review.pk}/",
            {
                "rating": 5,
                "images": [self.make_image()],
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)

        review.refresh_from_db()

        self.assertEqual(review.rating, 4)
        self.assertEqual(review.images.count(), 3)
        upload.assert_not_called()

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_other_user_cannot_add_image(self, upload):
        review = self.create_review()
        self.login(self.other)

        response = self.client.patch(
            f"{self.url}{review.pk}/",
            {"images": [self.make_image()]},
            format="multipart",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(review.images.count(), 0)
        upload.assert_not_called()

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_unauthenticated_upload_rejected(self, upload):
        self.client.credentials()

        response = self.post_review([self.make_image()])

        self.assertEqual(response.status_code, 401)
        self.assertEqual(Review.objects.count(), 0)
        upload.assert_not_called()

    @patch("reviews.image_service.cloudinary.uploader.destroy")
    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_upload_failure_rolls_back_review(
        self, upload, destroy
    ):
        upload.side_effect = [
            self.upload_result(1),
            Exception("Cloudinary unavailable"),
        ]

        response = self.post_review([
            self.make_image("first.png"),
            self.make_image("second.png"),
        ])

        self.assertEqual(response.status_code, 502)
        self.assertEqual(Review.objects.count(), 0)
        self.assertEqual(ReviewImage.objects.count(), 0)

        destroy.assert_called_once_with("review_photo_1")

    @patch("reviews.image_service.cloudinary.uploader.upload")
    def test_edit_failure_preserves_existing_review(self, upload):
        review = self.create_review()

        ReviewImage.objects.create(
            review=review,
            image=self.upload_result(1)["secure_url"],
        )

        upload.side_effect = Exception(
            "Cloudinary unavailable"
        )

        response = self.client.patch(
            f"{self.url}{review.pk}/",
            {
                "rating": 5,
                "comment": "Updated",
                "images": [self.make_image()],
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 502)

        review.refresh_from_db()

        self.assertEqual(review.rating, 4)
        self.assertEqual(review.comment, "Good")
        self.assertFalse(review.is_edited)
        self.assertEqual(review.images.count(), 1)



    def test_owner_can_delete_image(self):
        review = self.create_review()

        first = ReviewImage.objects.create(
            review=review,
            image=self.upload_result(1)["secure_url"],
        )

        second = ReviewImage.objects.create(
            review=review,
            image=self.upload_result(2)["secure_url"],
        )

        response = self.client.delete(
            f"{self.url}{review.pk}/images/{first.pk}/"
        )

        self.assertEqual(response.status_code, 204)

        review.refresh_from_db()

        self.assertTrue(review.is_edited)
        self.assertEqual(review.rating, 4)
        self.assertEqual(review.comment, "Good")
        self.assertEqual(review.images.count(), 1)

        self.assertTrue(
            ReviewImage.objects.filter(pk=second.pk).exists()
        )

    def test_other_user_cannot_delete_image(self):
        review = self.create_review()

        image = ReviewImage.objects.create(
            review=review,
            image=self.upload_result()["secure_url"],
        )

        self.login(self.other)

        response = self.client.delete(
            f"{self.url}{review.pk}/images/{image.pk}/"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(review.images.count(), 1)

    def test_unauthenticated_cannot_delete_image(self):
        review = self.create_review()

        image = ReviewImage.objects.create(
            review=review,
            image=self.upload_result()["secure_url"],
        )

        self.client.credentials()

        response = self.client.delete(
            f"{self.url}{review.pk}/images/{image.pk}/"
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(review.images.count(), 1)

    def test_delete_nonexistent_image(self):
        review = self.create_review()

        response = self.client.delete(
            f"{self.url}{review.pk}/images/999999/"
        )

        self.assertEqual(response.status_code, 404)

    def test_cannot_delete_image_from_different_review(self):
        review = self.create_review()

        other_review = Review.objects.create(
            user=self.other,
            recipe=self.recipe,
            rating=5,
            comment="Excellent",
        )

        image = ReviewImage.objects.create(
            review=other_review,
            image=self.upload_result()["secure_url"],
        )

        response = self.client.delete(
            f"{self.url}{review.pk}/images/{image.pk}/"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(other_review.images.count(), 1)


    @patch("reviews.image_service.cloudinary.uploader.destroy")
    def test_delete_image_cleans_cloudinary(self, destroy):
        review = self.create_review()

        image = ReviewImage.objects.create(
            review=review,
            image=self.upload_result()["secure_url"],
            public_id="review_photo_1",
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.delete(
                f"{self.url}{review.pk}/images/{image.pk}/"
            )

        self.assertEqual(response.status_code, 204)

        destroy.assert_called_once_with(
            "review_photo_1",
            resource_type="image",
            invalidate=True,
        )

    @patch("reviews.image_service.cloudinary.uploader.destroy")
    def test_delete_review_cleans_all_photos(self, destroy):
        review = self.create_review()

        for i in range(2):
            result = self.upload_result(i)

            ReviewImage.objects.create(
                review=review,
                image=result["secure_url"],
                public_id=result["public_id"],
            )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.delete(
                f"{self.url}{review.pk}/"
            )

        self.assertEqual(response.status_code, 204)
        self.assertEqual(Review.objects.count(), 0)
        self.assertEqual(ReviewImage.objects.count(), 0)
        self.assertEqual(destroy.call_count, 2)

    @patch("reviews.image_service.cloudinary.uploader.destroy")
    def test_delete_legacy_photo_without_public_id(self, destroy):
        review = self.create_review()

        image = ReviewImage.objects.create(
            review=review,
            image=self.upload_result()["secure_url"],
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.delete(
                f"{self.url}{review.pk}/images/{image.pk}/"
            )

        self.assertEqual(response.status_code, 204)
        self.assertEqual(review.images.count(), 0)
        destroy.assert_not_called()

   
    @patch("cloudinary.uploader.destroy")
    def test_recipe_deletion_cleans_review_photos(self, destroy):
        review = self.create_review()

        ReviewImage.objects.create(
            review=review,
            image=self.upload_result()["secure_url"],
            public_id="recipe_review_photo",
        )

        with self.captureOnCommitCallbacks(execute=True):
            self.recipe.delete()

        self.assertEqual(Review.objects.count(), 0)
        self.assertEqual(ReviewImage.objects.count(), 0)

        destroy.assert_called_once_with(
            "recipe_review_photo",
            resource_type="image",
            invalidate=True,
        )

    @patch("cloudinary.uploader.destroy")
    def test_user_deletion_cleans_review_photos(self, destroy):
        review = self.create_review()
        owner = review.user

        ReviewImage.objects.create(
            review=review,
            image=self.upload_result()["secure_url"],
            public_id="user_review_photo",
        )

        with self.captureOnCommitCallbacks(execute=True):
            owner.delete()

        self.assertEqual(Review.objects.count(), 0)
        self.assertEqual(ReviewImage.objects.count(), 0)

        destroy.assert_called_once_with(
            "user_review_photo",
            resource_type="image",
            invalidate=True,
        )
