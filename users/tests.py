from datetime import date, datetime
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from users.templatetags.custom_filters import humanized_date
from users.views import is_admin

User = get_user_model()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ProfileSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='alice',
            password='Password123!',
            email='alice@example.com',
            first_name='Alice',
            last_name='Smith',
        )

    def test_new_user_assigned_to_employee_group(self):
        self.assertTrue(self.user.groups.filter(name='Employee').exists())
        self.assertFalse(self.user.groups.filter(name='User').exists())

    def test_superuser_passes_is_admin_and_accesses_admin_dashboard(self):
        superuser = User.objects.create_superuser(
            username='super',
            password='Password123!',
            email='super@example.com',
        )
        self.assertTrue(is_admin(superuser))
        self.client.force_login(superuser)
        self.assertEqual(self.client.get(reverse('admin-dashboard')).status_code, 200)
        self.assertRedirects(self.client.get(reverse('dashboard')), reverse('admin-dashboard'))

    def test_non_admin_redirected_from_admin_dashboard(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(reverse('admin-dashboard')), reverse('no_permissions'))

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

    def test_password_reset_url_typo_fixed(self):
        self.assertEqual(reverse('password_reset'), '/users/password-reset/')
        self.assertEqual(self.client.get(reverse('password_reset')).status_code, 200)

    def test_humanized_date_handles_first_of_month_and_naive_datetime(self):
        self.assertEqual(humanized_date(None), 'No login record available')
        tz = timezone.get_current_timezone()
        feb_28 = timezone.make_aware(datetime(2026, 2, 28, 14, 30), tz)
        with patch('users.templatetags.custom_filters.timezone.localdate', return_value=date(2026, 3, 1)):
            self.assertEqual(humanized_date(feb_28), 'Yesterday at 02:30 PM')
            naive_mar_1 = datetime(2026, 3, 1, 9, 15)
            self.assertEqual(humanized_date(naive_mar_1), 'Today at 09:15 AM')
