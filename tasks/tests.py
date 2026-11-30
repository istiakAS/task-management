from datetime import date
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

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
