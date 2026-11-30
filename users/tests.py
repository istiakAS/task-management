from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class ProfileSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='alice',
            password='Password123!',
            email='alice@example.com',
            first_name='Alice',
            last_name='Smith',
        )

    def test_profile_views_require_login(self):
        for name in ['profile', 'edit_profile']:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302)
            self.assertIn('/users/sign_in/', response.url)

    def test_authenticated_user_can_view_and_edit_own_profile(self):
        self.client.force_login(self.user)
        profile_resp = self.client.get(reverse('profile'))
        self.assertEqual(profile_resp.status_code, 200)
        self.assertContains(profile_resp, 'alice@example.com')

        edit_resp = self.client.post(
            reverse('edit_profile'),
            {
                'email': 'alice.new@example.com',
                'first_name': 'Alice',
                'last_name': 'Updated',
                'bio': 'Updated bio',
            },
        )
        self.assertRedirects(edit_resp, reverse('profile'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'alice.new@example.com')
        self.assertEqual(self.user.bio, 'Updated bio')
