from datetime import date
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from tasks.forms import TaskModelForm
from tasks.models import Project, Task, TaskDetails

User = get_user_model()


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_USER='noreply@example.com',
)
class TaskSecurityAndSignalTests(TestCase):
    def setUp(self):
        self.manager_group, _ = Group.objects.get_or_create(name='Manager')
        self.employee_group, _ = Group.objects.get_or_create(name='Employee')

        self.manager = User.objects.create_user(
            username='manager1', password='Password123!', email='mgr@example.com'
        )
        self.manager.groups.add(self.manager_group)

        self.assigned_emp = User.objects.create_user(
            username='emp1', password='Password123!', email='emp1@example.com'
        )
        self.assigned_emp.groups.add(self.employee_group)

        self.other_emp = User.objects.create_user(
            username='emp2', password='Password123!', email='emp2@example.com'
        )
        self.other_emp.groups.add(self.employee_group)

        self.project = Project.objects.create(
            name='Alpha Project',
            description='Core project',
            start_date=date(2026, 1, 1),
        )
        self.task = Task.objects.create(
            project=self.project,
            title='Build API',
            description='Implement endpoints',
            due_date=date(2026, 12, 31),
            status='PENDING',
        )
        self.task.assigned_to.add(self.assigned_emp)
        self.details = TaskDetails.objects.create(
            task=self.task,
            priority=TaskDetails.HIGH,
            notes='Important deployment notes',
            asset=None,
        )

    def test_updating_task_preserves_task_details(self):
        self.task.title = 'Build REST API'
        self.task.save()
        self.assertTrue(TaskDetails.objects.filter(pk=self.details.pk).exists())

    def test_deleting_task_cascades_to_task_details(self):
        details_id = self.details.pk
        self.task.delete()
        self.assertFalse(TaskDetails.objects.filter(pk=details_id).exists())

    def test_assignment_signal_uses_settings_email_host_user(self):
        self.assertGreaterEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].from_email, 'noreply@example.com')

    def test_task_detail_renders_without_asset_and_shows_metadata(self):
        self.client.force_login(self.assigned_emp)
        response = self.client.get(reverse('task-details', args=[self.task.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Alpha Project')
        self.assertContains(response, 'Important deployment notes')
        self.assertContains(response, 'No asset uploaded.')

    def test_task_detail_renders_when_details_missing(self):
        self.details.delete()
        self.client.force_login(self.assigned_emp)
        response = self.client.get(reverse('task-details', args=[self.task.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No notes provided.')

    def test_anonymous_user_redirected_to_login(self):
        for url in [
            reverse('task-details', args=[self.task.id]),
            reverse('update-task', args=[self.task.id]),
            reverse('delete-task', args=[self.task.id]),
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn('/users/sign_in/', response.url)

    def test_unassigned_employee_cannot_access_task_detail(self):
        self.client.force_login(self.other_emp)
        response = self.client.get(reverse('task-details', args=[self.task.id]))
        self.assertRedirects(response, reverse('no_permissions'))

    def test_assigned_employee_can_update_status_but_cannot_edit_or_delete(self):
        self.client.force_login(self.assigned_emp)
        resp = self.client.post(
            reverse('task-details', args=[self.task.id]),
            {'task_status': 'IN_PROGRESS'},
        )
        self.assertRedirects(resp, reverse('task-details', args=[self.task.id]))
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'IN_PROGRESS')

        self.assertRedirects(
            self.client.get(reverse('update-task', args=[self.task.id])),
            reverse('no_permissions'),
        )
        self.assertRedirects(
            self.client.post(reverse('delete-task', args=[self.task.id])),
            reverse('no_permissions'),
        )

    def test_manager_can_update_and_delete_task(self):
        self.client.force_login(self.manager)
        resp = self.client.post(
            reverse('update-task', args=[self.task.id]),
            {
                'project': self.project.id,
                'title': 'Updated Title',
                'description': 'Updated desc',
                'due_date_year': '2026',
                'due_date_month': '12',
                'due_date_day': '31',
                'assigned_to': [self.assigned_emp.id],
                'priority': TaskDetails.MEDIUM,
                'notes': 'Updated notes',
            },
        )
        self.assertRedirects(resp, reverse('update-task', args=[self.task.id]))
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, 'Updated Title')

        del_resp = self.client.post(reverse('delete-task', args=[self.task.id]))
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(Task.objects.filter(pk=self.task.id).exists())

    def test_manager_dashboard_passes_task_counts_and_filters(self):
        Task.objects.create(
            project=self.project,
            title='Completed Task',
            description='Done',
            due_date=date(2026, 12, 31),
            status='COMPLETED',
        )
        self.client.force_login(self.manager)
        resp = self.client.get(reverse('manager-dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['counts']['total'], 2)
        self.assertEqual(resp.context['counts']['completed'], 1)
        self.assertEqual(resp.context['counts']['pending'], 1)
        self.assertEqual(resp.context['counts']['in_progress'], 0)

        filtered = self.client.get(reverse('manager-dashboard') + '?type=completed')
        self.assertEqual(list(filtered.context['tasks'].values_list('title', flat=True)), ['Completed Task'])

    def test_employee_dashboard_shows_only_assigned_tasks_and_counts(self):
        today = timezone.localdate()
        today_task = Task.objects.create(
            project=self.project,
            title='My Today Task',
            description='Due today',
            due_date=today,
            status='COMPLETED',
        )
        today_task.assigned_to.add(self.assigned_emp)

        other_task = Task.objects.create(
            project=self.project,
            title='Other User Task',
            description='Not mine',
            due_date=today,
            status='PENDING',
        )
        other_task.assigned_to.add(self.other_emp)

        self.client.force_login(self.assigned_emp)
        resp = self.client.get(reverse('user-dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Build API')
        self.assertContains(resp, 'My Today Task')
        self.assertNotContains(resp, 'Other User Task')
        self.assertEqual(resp.context['counts']['total'], 2)
        self.assertEqual(resp.context['counts']['completed'], 1)
        self.assertEqual(resp.context['counts']['pending'], 1)
        self.assertEqual(list(resp.context['todays_tasks'].values_list('title', flat=True)), ['My Today Task'])

    def test_view_project_checks_tasks_view_project_permission(self):
        perm = Permission.objects.get(codename='view_project', content_type__app_label='tasks')
        self.client.force_login(self.assigned_emp)
        denied = self.client.get(reverse('view-task'))
        self.assertEqual(denied.status_code, 302)
        self.assertTrue(denied.url.startswith(reverse('no_permissions')))

        self.assigned_emp.user_permissions.add(perm)
        allowed = self.client.get(reverse('view-task'))
        self.assertEqual(allowed.status_code, 200)
        self.assertContains(allowed, 'Alpha Project')

    def test_task_model_form_includes_project_and_project_crud_works(self):
        self.assertIn('project', TaskModelForm().fields)

        self.client.force_login(self.assigned_emp)
        self.assertEqual(self.client.get(reverse('project-list')).status_code, 200)
        self.assertRedirects(self.client.get(reverse('create-project')), reverse('no_permissions'))

        self.client.force_login(self.manager)
        create_resp = self.client.post(
            reverse('create-project'),
            {
                'name': 'Beta Project',
                'description': 'Second project',
                'start_date_year': '2026',
                'start_date_month': '6',
                'start_date_day': '15',
            },
        )
        self.assertRedirects(create_resp, reverse('project-list'))
        self.assertTrue(Project.objects.filter(name='Beta Project').exists())

    def test_create_and_update_task_invalid_post_renders_errors(self):
        add_perm = Permission.objects.get(codename='add_task', content_type__app_label='tasks')
        self.manager.user_permissions.add(add_perm)
        self.client.force_login(self.manager)

        create_resp = self.client.post(reverse('create-task'), {'title': ''})
        self.assertEqual(create_resp.status_code, 200)
        self.assertIn('task_form', create_resp.context)
        self.assertIn('task_detail_form', create_resp.context)
        self.assertTrue(create_resp.context['task_form'].errors)

        update_resp = self.client.post(reverse('update-task', args=[self.task.id]), {'title': ''})
        self.assertEqual(update_resp.status_code, 200)
        self.assertIn('task_form', update_resp.context)
        self.assertIn('task_detail_form', update_resp.context)
        self.assertTrue(update_resp.context['task_form'].errors)

    def test_phase4_templates_responsive_and_consistent(self):
        add_perm = Permission.objects.get(codename='add_task', content_type__app_label='tasks')
        view_proj_perm = Permission.objects.get(codename='view_project', content_type__app_label='tasks')
        self.manager.user_permissions.add(add_perm, view_proj_perm)
        self.client.force_login(self.manager)

        dash_resp = self.client.get(reverse('manager-dashboard'))
        self.assertContains(dash_resp, 'max-w-7xl')
        self.assertContains(dash_resp, 'grid-cols-1 md:grid-cols-2 lg:grid-cols-4')
        self.assertNotContains(dash_resp, 'w-[1450px]')
        self.assertNotContains(dash_resp, 'placekitten.com')
        self.assertNotContains(dash_resp, 'index.html')
        self.assertContains(dash_resp, 'TaskMaster')

        create_get = self.client.get(reverse('create-task'))
        self.assertContains(create_get, 'Create Task')

        update_get = self.client.get(reverse('update-task', args=[self.task.id]))
        self.assertContains(update_get, 'Update Task')

        show_resp = self.client.get(reverse('view-task'))
        self.assertContains(show_resp, 'TaskMaster')
        self.assertContains(show_resp, 'Projects Overview')
        self.assertContains(show_resp, 'glass-card')
        self.assertNotContains(show_resp, 'bg-white ')

        detail_resp = self.client.get(reverse('task-details', args=[self.task.id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'glass-card')
        self.assertNotContains(detail_resp, 'bg-white ')
