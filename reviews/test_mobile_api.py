from django.contrib.auth.models import User
from rest_framework.test import APITestCase
from rest_framework.authtoken.models import Token
from recipes.models import Recipe
from .models import Review


class MobileApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='reviewer', password='Strong!Pass928')
        self.other = User.objects.create_user(username='other', password='Strong!Pass928')
        self.recipe = Recipe.objects.create(name='Soup')
        self.url = '/api/reviews/'

    def login(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + token.key)

    def test_review_permissions_and_validation(self):
        data = {'recipe': self.recipe.pk, 'rating': 4, 'comment': 'Good'}
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url, data).status_code, 401)
        self.login(self.user)
        for rating in (0, 6):
            self.assertEqual(self.client.post(self.url, {**data, 'rating': rating}).status_code, 400)
        self.assertEqual(self.client.post(self.url, {'recipe': self.recipe.pk}).status_code, 400)
        result = self.client.post(self.url, data)
        self.assertEqual(result.status_code, 201)
        pk = result.data['id']
        self.assertEqual(self.client.post(self.url, data).status_code, 400)
        edit = f'{self.url}{pk}/edit/'
        delete = f'{self.url}{pk}/delete/'
        self.assertEqual(self.client.post(edit, {'recipe': Recipe.objects.create(name='Rice').pk}).status_code, 400)
        self.login(self.other)
        self.assertEqual(self.client.post(edit, {'rating': 5}).status_code, 403)
        self.assertEqual(self.client.post(delete).status_code, 403)
        self.login(self.user)
        self.assertEqual(self.client.post(edit, {'rating': 5}).status_code, 200)
        self.assertEqual(self.client.post(delete).status_code, 200)
        self.assertFalse(Review.objects.filter(pk=pk).exists())

    def test_token_lifecycle(self):
        response = self.client.post('/api/auth/login/', {'username': self.user.username, 'password': 'Strong!Pass928'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['user_id'], self.user.pk)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + response.data['token'])
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    def test_register(self):
        url = '/api/auth/register/'
        self.assertEqual(self.client.post(url, {'username': 'newuser', 'password1': '123', 'password2': '123'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'username': 'newuser', 'password1': 'Zebra!9284forest'}).status_code, 400)
        data = {'username': 'newuser', 'password1': 'Zebra!9284forest', 'password2': 'Zebra!9284forest'}
        self.assertEqual(self.client.post(url, data).status_code, 201)
        self.assertEqual(self.client.post(url, data).status_code, 400)
