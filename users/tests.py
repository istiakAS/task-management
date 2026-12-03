from datetime import date, datetime
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from users.roles import ROLE_DEFINITIONS, sync_roles_and_permissions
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

    def test_non_admin_blocked_from_admin_dashboard_and_group_routes(self):
        self.client.force_login(self.user)
        for url in [
            reverse('admin-dashboard'),
            reverse('assign-role', args=[self.user.id]),
            reverse('create-group'),
            reverse('group_list'),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 403)
            self.assertContains(resp, '403 Forbidden', status_code=403)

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

    def test_phase4_public_and_account_templates_consistency(self):
        home_resp = self.client.get(reverse('home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, 'if (userMenuButton && userMenu)')
        self.assertContains(home_resp, 'rgba(6, 102, 163, 0.55)')
        self.assertContains(home_resp, 'rgba(112, 28, 126, 0.50)')
        self.assertContains(home_resp, 'bg-transparent')
        self.assertContains(home_resp, 'bg-slate-900/60 backdrop-blur-md border border-white/10 text-white')
        self.assertContains(home_resp, f'href="{reverse("sign_in")}"')
        self.assertContains(home_resp, f'href="{reverse("sign-up")}"')
        self.assertNotContains(home_resp, 'href="#">Get Started')
        self.assertNotContains(home_resp, 'href="#">Start Free Trial')

        no_perm_resp = self.client.get(reverse('no_permissions'))
        self.assertEqual(no_perm_resp.status_code, 200)
        self.assertContains(no_perm_resp, 'TaskMaster')

        reset_resp = self.client.get(reverse('password_reset'))
        self.assertContains(reset_resp, 'Reset Password')
        self.assertNotContains(reset_resp, '<h2 class="text-2xl font-bold text-center mb-6">\n                Sign In')

        self.client.force_login(self.user)
        pw_change_resp = self.client.get(reverse('password-change'))
        self.assertContains(pw_change_resp, 'Change Password')

        pw_done_resp = self.client.get(reverse('password_change_done'))
        self.assertContains(pw_done_resp, 'Password Changed Successfully')
        self.assertContains(pw_done_resp, 'TaskMaster')

        superuser = User.objects.create_superuser(
            username='admin_ui', password='Password123!', email='adminui@example.com'
        )
        self.client.force_login(superuser)
        admin_resp = self.client.get(reverse('admin-dashboard'))
        self.assertEqual(admin_resp.status_code, 200)
        self.assertContains(admin_resp, 'TaskMaster')
        self.assertContains(admin_resp, '@tailwindcss/browser@4')
        self.assertContains(admin_resp, 'cosmic-bg')
        self.assertContains(admin_resp, 'min-h-screen flex flex-col')
        self.assertNotContains(admin_resp, 'bg-white ')
        self.assertNotContains(admin_resp, 'bg-gray-100')
        self.assertNotContains(admin_resp, 'avater.png')
        self.assertNotContains(admin_resp, 'index.html')

        group_resp = self.client.get(reverse('group_list'))
        self.assertEqual(group_resp.status_code, 200)
        self.assertContains(group_resp, 'bg-slate-900/60')
        self.assertNotContains(group_resp, 'bg-gray-100')
        self.assertNotContains(group_resp, 'bg-gray-50')

        signup_resp = self.client.get(reverse('sign-up'))
        self.assertEqual(signup_resp.status_code, 200)
        self.assertContains(signup_resp, 'glass-card')
        self.assertNotContains(signup_resp, 'bg-white ')

    def test_five_roles_synced_and_landing_page_redesigned(self):
        sync_roles_and_permissions()
        for role_def in ROLE_DEFINITIONS:
            self.assertTrue(Group.objects.filter(name=role_def['name']).exists())

        team_lead_group = Group.objects.get(name='Team Lead')
        self.assertTrue(team_lead_group.permissions.filter(codename='change_task').exists())
        self.assertFalse(team_lead_group.permissions.filter(codename='delete_project').exists())

        observer_group = Group.objects.get(name='Client / Observer')
        self.assertTrue(observer_group.permissions.filter(codename='view_project').exists())
        self.assertFalse(observer_group.permissions.filter(codename='change_task').exists())

        home_resp = self.client.get(reverse('home'))
        self.assertContains(home_resp, 'Live Workflow Preview')
        self.assertContains(home_resp, 'Team Lead')
        self.assertContains(home_resp, 'Client / Observer')
        self.assertNotContains(home_resp, 'href="#"')

    def test_admin_function_views_require_login(self):
        for url in [
            reverse('assign-role', args=[self.user.id]),
            reverse('create-group'),
            reverse('group_list'),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn('/users/sign_in/', resp.url)

    def test_admin_dashboard_has_interactive_kpi_cards_and_task_filtering(self):
        from datetime import date
        from tasks.models import Project, Task

        superuser = User.objects.create_superuser(
            username='admin_kpi', password='Password123!', email='adminkpi@example.com'
        )
        project = Project.objects.create(name='Admin Proj', start_date=date(2026, 1, 1))
        Task.objects.create(project=project, title='Admin Done Task', description='Done', due_date=date(2026, 12, 31), status='COMPLETED')
        Task.objects.create(project=project, title='Admin Pending Task', description='Pending', due_date=date(2026, 12, 31), status='PENDING')

        self.client.force_login(superuser)
        resp = self.client.get(reverse('admin-dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-filter-card="all"')
        self.assertContains(resp, 'data-filter-card="completed"')
        self.assertContains(resp, 'data-filter-trigger="overdue"')
        self.assertContains(resp, 'id="tasks-table"')
        self.assertContains(resp, 'Admin Done Task')
        self.assertContains(resp, 'Admin Pending Task')

        filtered = self.client.get(reverse('admin-dashboard') + '?type=completed')
        self.assertContains(filtered, 'Admin Done Task')
        self.assertNotContains(filtered, 'Admin Pending Task')

    def test_login_rate_limiting_open_redirect_and_security_headers(self):
        from decouple import config
        from django.conf import settings

        # Security hardening & Render static/DB settings
        env_debug = config('DEBUG', default=False, cast=bool)
        self.assertTrue(settings.SECURE_BROWSER_XSS_FILTER)
        self.assertEqual(settings.X_FRAME_OPTIONS, 'DENY')
        self.assertTrue(settings.SECURE_CONTENT_TYPE_NOSNIFF)
        self.assertEqual('debug_toolbar' in settings.INSTALLED_APPS, env_debug)
        self.assertEqual(
            'debug_toolbar.middleware.DebugToolbarMiddleware' in settings.MIDDLEWARE,
            env_debug,
        )
        self.assertEqual(settings.CSRF_COOKIE_SECURE, not env_debug)
        self.assertEqual(settings.SESSION_COOKIE_SECURE, not env_debug)
        self.assertIn('whitenoise.middleware.WhiteNoiseMiddleware', settings.MIDDLEWARE)
        self.assertEqual(
            settings.STORAGES['staticfiles']['BACKEND'],
            'whitenoise.storage.CompressedManifestStaticFilesStorage',
        )
        self.assertEqual(settings.DATABASES['default']['ENGINE'], 'django.db.backends.postgresql')

        # Open redirect protection on ?next=
        ok_login = self.client.post(
            reverse('sign_in') + '?next=https://evil.example.com/phish',
            {'username': 'alice', 'password': 'Password123!'},
        )
        self.assertEqual(ok_login.status_code, 302)
        self.assertFalse(ok_login.url.startswith('https://evil.example.com'))
        self.client.logout()

        # Brute-force rate limiting: 5 consecutive failed logins trigger 429 lockout
        login_url = reverse('sign_in')
        for attempt in range(4):
            resp = self.client.post(login_url, {'username': 'alice', 'password': 'WrongPassword!'})
            self.assertEqual(resp.status_code, 200)

        fifth_resp = self.client.post(login_url, {'username': 'alice', 'password': 'WrongPassword!'})
        self.assertEqual(fifth_resp.status_code, 429)
        self.assertContains(fifth_resp, 'Too many consecutive failed login attempts', status_code=429)

        # Blocked even with valid password during active lockout
        blocked_valid = self.client.post(login_url, {'username': 'alice', 'password': 'Password123!'})
        self.assertEqual(blocked_valid.status_code, 429)

        # After lockout expires, valid login succeeds and clears counter
        session = self.client.session
        session['login_lockout_until'] = 1
        session.save()
        unblocked = self.client.post(login_url, {'username': 'alice', 'password': 'Password123!'})
        self.assertEqual(unblocked.status_code, 302)
        self.assertEqual(unblocked.headers.get('X-Frame-Options'), 'DENY')
        self.assertEqual(unblocked.headers.get('X-Content-Type-Options'), 'nosniff')

    def test_one_click_demo_login_buttons_and_role_redirects(self):
        login_page = self.client.get(reverse('sign_in'))
        self.assertEqual(login_page.status_code, 200)
        self.assertContains(login_page, 'Demo Admin')
        self.assertContains(login_page, 'Demo Manager')
        self.assertContains(login_page, 'Demo Employee')

        # GET should not authenticate; redirects to sign_in
        get_demo = self.client.get(reverse('demo-login', args=['admin']))
        self.assertEqual(get_demo.status_code, 302)

        for role, expected_dash in [
            ('admin', 'admin-dashboard'),
            ('manager', 'manager-dashboard'),
            ('employee', 'user-dashboard'),
        ]:
            resp = self.client.post(reverse('demo-login', args=[role]))
            self.assertRedirects(resp, reverse('dashboard'), fetch_redirect_response=False)
            dash_redirect = self.client.get(reverse('dashboard'))
            self.assertRedirects(dash_redirect, reverse(expected_dash), fetch_redirect_response=False)
            self.client.logout()

        # Invalid demo role does not log user in
        bad_resp = self.client.post(reverse('demo-login', args=['superhacker']))
        self.assertRedirects(bad_resp, reverse('sign_in'))
