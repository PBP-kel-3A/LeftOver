
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ReviewMigrationTest(TransactionTestCase):
    migrate_from = [
        ('reviews', '0004_alter_reviewimage_image')
    ]

    migrate_to = [
        (
            'reviews',
            '0005_alter_review_rating_review_unique_review_recipe_user_and_more',
        )
    ]

    def test_clean_existing_reviews(self):
        executor = MigrationExecutor(connection)
        latest_targets = executor.loader.graph.leaf_nodes()

        try:
            # Restore the old schema in the test database.
            executor.migrate(self.migrate_from)

            old_apps = executor.loader.project_state(
                self.migrate_from
            ).apps

            User = old_apps.get_model('auth', 'User')
            Recipe = old_apps.get_model('recipes', 'Recipe')
            Review = old_apps.get_model('reviews', 'Review')

            user1 = User.objects.create(username='migration_user1')
            user2 = User.objects.create(username='migration_user2')
            user3 = User.objects.create(username='migration_user3')

            recipe = Recipe.objects.create(
                name='Migration Test Recipe'
            )

            old_review = Review.objects.create(
                recipe=recipe,
                user=user1,
                rating=3,
            )

            latest_review = Review.objects.create(
                recipe=recipe,
                user=user1,
                rating=5,
            )

            invalid_zero = Review.objects.create(
                recipe=recipe,
                user=user2,
                rating=0,
            )

            invalid_high = Review.objects.create(
                recipe=recipe,
                user=user2,
                rating=6,
            )

            normal_review = Review.objects.create(
                recipe=recipe,
                user=user3,
                rating=4,
            )

            # Apply the updated migration.
            executor = MigrationExecutor(connection)
            executor.migrate(self.migrate_to)

            new_apps = executor.loader.project_state(
                self.migrate_to
            ).apps

            Review = new_apps.get_model('reviews', 'Review')

            self.assertEqual(Review.objects.count(), 2)

            self.assertFalse(
                Review.objects.filter(pk=old_review.pk).exists()
            )

            self.assertTrue(
                Review.objects.filter(pk=latest_review.pk).exists()
            )

            self.assertFalse(
                Review.objects.filter(pk=invalid_zero.pk).exists()
            )

            self.assertFalse(
                Review.objects.filter(pk=invalid_high.pk).exists()
            )

            self.assertTrue(
                Review.objects.filter(pk=normal_review.pk).exists()
            )

        finally:
            # Restore the latest schema for other tests.
            executor = MigrationExecutor(connection)
            executor.migrate(latest_targets)
