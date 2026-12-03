from datetime import date, timedelta
from collections import Counter
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from tasks.forms import TaskDetailModelForm, TaskModelForm
from tasks.models import Project, Task, TaskDetails, SubTask, TaskActivityLog
from users.roles import is_admin, is_employee, is_manager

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
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, '403 Forbidden', status_code=403)

    def test_assigned_employee_can_update_status_and_comment_but_cannot_edit_or_delete(self):
        self.client.force_login(self.assigned_emp)
        resp = self.client.post(
            reverse('task-details', args=[self.task.id]),
            {'task_status': 'IN_PROGRESS'},
        )
        self.assertRedirects(resp, reverse('task-details', args=[self.task.id]))
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'IN_PROGRESS')

        comment_resp = self.client.post(
            reverse('task-details', args=[self.task.id]),
            {'content': 'Working on endpoint serialization now.'},
        )
        self.assertRedirects(comment_resp, reverse('task-details', args=[self.task.id]))
        self.assertTrue(self.task.comments.filter(author=self.assigned_emp).exists())

        self.assertEqual(self.client.get(reverse('update-task', args=[self.task.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('delete-task', args=[self.task.id])).status_code, 403)

        # Dynamic UI filtering: Employee should not see Create Task, Create Project, Groups, or Delete buttons
        emp_dash = self.client.get(reverse('user-dashboard'))
        self.assertNotContains(emp_dash, 'Create Task')
        self.assertNotContains(emp_dash, 'Create Project')
        self.assertNotContains(emp_dash, '>Groups<')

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
        plain_user = User.objects.create_user(
            username='plain_user', password='Password123!', email='plain@example.com'
        )
        plain_user.groups.clear()
        self.client.force_login(plain_user)
        denied = self.client.get(reverse('view-task'))
        self.assertEqual(denied.status_code, 403)

        plain_user.user_permissions.add(perm)
        allowed = self.client.get(reverse('view-task'))
        self.assertEqual(allowed.status_code, 200)
        self.assertContains(allowed, 'Alpha Project')

    def test_task_model_form_includes_project_and_project_crud_works(self):
        self.assertIn('project', TaskModelForm().fields)

        self.client.force_login(self.assigned_emp)
        self.assertEqual(self.client.get(reverse('project-list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('create-project')).status_code, 403)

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
        self.assertContains(dash_resp, 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-4')
        self.assertContains(dash_resp, 'overflow-x-auto')
        self.assertContains(dash_resp, 'id="menu-toggle"')
        self.assertContains(dash_resp, 'id="mobile-menu"')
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

    def test_bento_dashboard_overdue_and_project_progress_metrics(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        Task.objects.create(
            project=self.project,
            title='Overdue Blocker',
            description='Late task',
            due_date=yesterday,
            status='IN_PROGRESS',
        )
        Task.objects.create(
            project=self.project,
            title='Done Deliverable',
            description='Shipped',
            due_date=yesterday,
            status='COMPLETED',
        )
        self.client.force_login(self.manager)
        resp = self.client.get(reverse('manager-dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['counts']['overdue'], 1)
        self.assertContains(resp, 'Status Breakdown')
        self.assertContains(resp, 'Project Progress')
        self.assertContains(resp, 'Recent Activity')

        overdue_resp = self.client.get(reverse('manager-dashboard') + '?type=overdue')
        self.assertEqual(list(overdue_resp.context['tasks'].values_list('title', flat=True)), ['Overdue Blocker'])

    def test_full_project_crud_and_role_permissions(self):
        team_lead_group, _ = Group.objects.get_or_create(name='Team Lead')
        lead = User.objects.create_user(username='lead1', password='Password123!', email='lead@example.com')
        lead.groups.set([team_lead_group])

        observer_group, _ = Group.objects.get_or_create(name='Client / Observer')
        observer = User.objects.create_user(username='client1', password='Password123!', email='client@example.com')
        observer.groups.set([observer_group])

        other_project = Project.objects.create(
            name='Secret Project',
            description='Unassigned project',
            start_date=date(2026, 2, 1),
            manager=self.manager,
        )
        self.project.members.add(lead, observer)

        # Team Lead can view assigned project & create/edit tasks in it, but cannot view unassigned project or create/delete projects
        self.client.force_login(lead)
        self.assertRedirects(self.client.get(reverse('root-dashboard')), reverse('manager-dashboard'))
        self.assertEqual(self.client.get(reverse('project-detail', args=[self.project.id])).status_code, 200)
        self.assertEqual(self.client.get(reverse('project-detail', args=[other_project.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse('create-project')).status_code, 403)
        self.assertEqual(self.client.get(reverse('update-project', args=[self.project.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse('delete-project', args=[self.project.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('delete-task', args=[self.task.id])).status_code, 403)

        # Employee only sees projects they belong to and cannot access unassigned projects
        self.client.force_login(self.other_emp)
        self.assertEqual(self.client.get(reverse('project-detail', args=[self.project.id])).status_code, 403)

        # Client / Observer has read-only access ONLY to assigned projects, cannot mutate status or post comments
        self.client.force_login(observer)
        self.assertRedirects(self.client.get(reverse('dashboard')), reverse('observer-dashboard'))
        obs_dash = self.client.get(reverse('observer-dashboard'))
        self.assertEqual(obs_dash.status_code, 200)
        self.assertContains(obs_dash, 'Read-Only View')
        self.assertNotContains(obs_dash, 'Secret Project')
        self.assertEqual(self.client.get(reverse('project-detail', args=[other_project.id])).status_code, 403)

        task_detail = self.client.get(reverse('task-details', args=[self.task.id]))
        self.assertEqual(task_detail.status_code, 200)
        self.assertContains(task_detail, 'Read-Only Stakeholder View')
        self.assertNotContains(task_detail, 'Post Comment')
        self.assertEqual(
            self.client.post(reverse('task-details', args=[self.task.id]), {'task_status': 'COMPLETED'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('task-details', args=[self.task.id]), {'content': 'Blocked comment'}).status_code,
            403,
        )
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'PENDING')

        # Manager cannot access Admin role/group management, but has full Project CRUD on managed projects
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse('group_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin-dashboard')).status_code, 403)

        update_resp = self.client.post(
            reverse('update-project', args=[self.project.id]),
            {
                'name': 'Alpha Project v2',
                'description': 'Updated scope',
                'start_date_year': '2026',
                'start_date_month': '1',
                'start_date_day': '15',
            },
        )
        self.assertRedirects(update_resp, reverse('project-list'))
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Alpha Project v2')

        del_get = self.client.get(reverse('delete-project', args=[self.project.id]))
        self.assertEqual(del_get.status_code, 200)
        self.assertContains(del_get, 'Alpha Project v2')
        del_post = self.client.post(reverse('delete-project', args=[self.project.id]))
        self.assertRedirects(del_post, reverse('project-list'))
        self.assertFalse(Project.objects.filter(pk=self.project.id).exists())

    def test_interactive_kpi_cards_and_filter_controls_on_dashboards(self):
        for user, url in [
            (self.manager, reverse('manager-dashboard')),
            (self.assigned_emp, reverse('user-dashboard')),
        ]:
            self.client.force_login(user)
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'data-filter-card="all"')
            self.assertContains(resp, 'data-filter-card="completed"')
            self.assertContains(resp, 'data-filter-card="in_progress"')
            self.assertContains(resp, 'data-filter-card="pending"')
            self.assertContains(resp, 'data-filter-trigger="overdue"')
            self.assertContains(resp, 'cursor-pointer')
            self.assertContains(resp, 'ring-2 ring-cyan-400')
            self.assertContains(resp, 'id="tasks-table"')
            self.assertContains(resp, 'id="tasks-clear-filter"')
            self.assertContains(resp, 'id="tasks-empty-state"')
            self.assertContains(resp, 'data-task-row')
            self.assertContains(resp, 'data-status="PENDING"')

    def test_seed_demo_data_command_is_idempotent(self):
        from io import StringIO
        from django.core.management import call_command

        out1 = StringIO()
        call_command('seed_demo_data', stdout=out1)
        self.assertEqual(Project.objects.count(), 6)
        self.assertEqual(Task.objects.count(), 13)
        self.assertEqual(TaskDetails.objects.count(), 13)

        out2 = StringIO()
        call_command('seed_demo_data', stdout=out2)
        self.assertIn('0 project(s) created, 0 task(s) created', out2.getvalue())
        self.assertEqual(Project.objects.count(), 6)
        self.assertEqual(Task.objects.count(), 13)

    def test_assigned_to_uses_dark_select_multiple_and_saves_multiple_users(self):
        from django import forms

        form = TaskModelForm()
        widget = form.fields['assigned_to'].widget
        self.assertIsInstance(widget, forms.SelectMultiple)
        self.assertNotIsInstance(widget, forms.CheckboxSelectMultiple)
        self.assertIn('bg-slate-900/80', widget.attrs['class'])
        self.assertIn('border-white/15', widget.attrs['class'])

        self.client.force_login(self.manager)
        get_resp = self.client.get(reverse('create-task'))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'name="assigned_to"')
        self.assertContains(get_resp, 'assigned-to-dropdown-trigger')
        self.assertNotContains(get_resp, 'type="checkbox" name="assigned_to"')

        post_resp = self.client.post(
            reverse('create-task'),
            {
                'project': self.project.id,
                'title': 'Multi Assignee Task',
                'description': 'Verify multi-select dropdown submission',
                'due_date_year': '2026',
                'due_date_month': '12',
                'due_date_day': '25',
                'assigned_to': [self.assigned_emp.id, self.other_emp.id],
                'priority': TaskDetails.HIGH,
                'notes': 'Multi-select notes',
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        created_task = Task.objects.get(title='Multi Assignee Task')
        self.assertEqual(
            set(created_task.assigned_to.values_list('id', flat=True)),
            {self.assigned_emp.id, self.other_emp.id},
        )

        update_resp = self.client.post(
            reverse('update-task', args=[created_task.id]),
            {
                'project': self.project.id,
                'title': 'Multi Assignee Task Updated',
                'description': 'Updated multi-select submission',
                'due_date_year': '2026',
                'due_date_month': '12',
                'due_date_day': '26',
                'assigned_to': [self.other_emp.id],
                'priority': TaskDetails.MEDIUM,
                'notes': 'Updated notes',
            },
        )
        self.assertRedirects(update_resp, reverse('update-task', args=[created_task.id]))
        created_task.refresh_from_db()
        self.assertEqual(list(created_task.assigned_to.values_list('id', flat=True)), [self.other_emp.id])

    def test_role_group_cache_prevents_duplicate_queries_and_invalidates_on_mutation(self):
        user = User.objects.create_user(
            username='cached_role_user', password='Password123!', email='cached@example.com'
        )
        user.groups.set([self.manager_group])
        fresh_user = User.objects.get(pk=user.pk)

        with CaptureQueriesContext(connection) as ctx:
            self.assertFalse(is_admin(fresh_user))
            self.assertTrue(is_manager(fresh_user))
            self.assertFalse(is_employee(fresh_user))
            self.assertTrue(is_manager(fresh_user))

        auth_group_queries = [q['sql'] for q in ctx if 'auth_group' in q['sql']]
        self.assertEqual(len(auth_group_queries), 1)
        self.assertEqual(fresh_user._cached_group_names, {'Manager'})

        fresh_user.groups.set([self.employee_group])
        self.assertFalse(hasattr(fresh_user, '_cached_group_names'))
        self.assertFalse(is_manager(fresh_user))
        self.assertTrue(is_employee(fresh_user))

    def test_dashboards_and_task_detail_avoid_n_plus_one_queries(self):
        for idx in range(5):
            task = Task.objects.create(
                project=self.project,
                title=f'Perf Task {idx}',
                description='Performance regression check',
                due_date=date(2026, 12, 20),
                status='PENDING' if idx % 2 == 0 else 'COMPLETED',
            )
            task.assigned_to.set([self.assigned_emp, self.other_emp])
            TaskDetails.objects.create(task=task, priority=TaskDetails.MEDIUM)
            SubTask.objects.create(task=task, title=f'Subtask A {idx}', is_completed=True)
            SubTask.objects.create(task=task, title=f'Subtask B {idx}', is_completed=False)

        # Verify constant O(1) queries (no N+1 and 0 duplicate SQL queries) on dashboards & detail
        self.client.force_login(self.manager)
        with CaptureQueriesContext(connection) as mgr_ctx:
            mgr_resp = self.client.get(reverse('manager-dashboard'))
        self.assertEqual(mgr_resp.status_code, 200)
        mgr_sqls = [q['sql'] for q in mgr_ctx]
        self.assertLessEqual(len(mgr_sqls), 12)
        self.assertEqual(max(Counter(mgr_sqls).values()), 1)

        self.client.force_login(self.assigned_emp)
        with CaptureQueriesContext(connection) as emp_ctx:
            emp_resp = self.client.get(reverse('user-dashboard'))
        self.assertEqual(emp_resp.status_code, 200)
        emp_sqls = [q['sql'] for q in emp_ctx]
        self.assertLessEqual(len(emp_sqls), 11)
        self.assertEqual(max(Counter(emp_sqls).values()), 1)

        self.client.force_login(self.manager)
        with CaptureQueriesContext(connection) as detail_ctx:
            detail_resp = self.client.get(reverse('task-details', args=[self.task.id]))
        self.assertEqual(detail_resp.status_code, 200)
        detail_sqls = [q['sql'] for q in detail_ctx]
        self.assertLessEqual(len(detail_sqls), 11)
        self.assertEqual(max(Counter(detail_sqls).values()), 1)

    def test_workload_bottleneck_alert_and_form_indicators(self):
        # Assign 6 active tasks (>5) to assigned_emp to trigger Bottleneck Alert
        for idx in range(5):
            t = Task.objects.create(
                project=self.project,
                title=f'Load Task {idx}',
                description='Workload test',
                due_date=timezone.localdate() + timedelta(days=5),
                status='IN_PROGRESS',
            )
            t.assigned_to.add(self.assigned_emp)

        self.client.force_login(self.manager)
        resp = self.client.get(reverse('manager-dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Team Workload &amp; Bottlenecks')
        self.assertContains(resp, 'Bottleneck Alert')

        form_resp = self.client.get(reverse('create-task'))
        self.assertEqual(form_resp.status_code, 200)
        self.assertContains(form_resp, 'data-overloaded="true"')
        self.assertContains(form_resp, 'data-active="6"')

    def test_focus_timer_subtasks_audit_log_and_overdue_escalation(self):
        # Overdue task setup
        overdue_task = Task.objects.create(
            project=self.project,
            title='Critical Overdue Task',
            description='Needs escalation',
            due_date=timezone.localdate() - timedelta(days=2),
            status='IN_PROGRESS',
        )
        overdue_task.assigned_to.add(self.assigned_emp)
        self.assertTrue(overdue_task.is_overdue)

        # CLI command check_overdue_tasks logs escalation idempotently
        call_command('check_overdue_tasks')
        self.assertEqual(
            TaskActivityLog.objects.filter(
                task=overdue_task,
                action_type=TaskActivityLog.ACTION_OVERDUE_ESCALATED,
            ).count(),
            1,
        )
        call_command('check_overdue_tasks')
        self.assertEqual(
            TaskActivityLog.objects.filter(
                task=overdue_task,
                action_type=TaskActivityLog.ACTION_OVERDUE_ESCALATED,
            ).count(),
            1,
        )

        # Manager dashboard displays Overdue Escalations banner
        self.client.force_login(self.manager)
        mgr_resp = self.client.get(reverse('manager-dashboard'))
        self.assertContains(mgr_resp, 'Overdue Escalations:')

        # Assigned employee toggles focus timer start -> pause
        self.client.force_login(self.assigned_emp)
        start_resp = self.client.post(reverse('toggle-task-timer', args=[overdue_task.id]))
        self.assertEqual(start_resp.status_code, 200)
        self.assertTrue(start_resp.json()['is_running'])

        overdue_task.refresh_from_db()
        overdue_task.timer_started_at = timezone.now() - timedelta(seconds=125)
        overdue_task.save(update_fields=['timer_started_at'])

        pause_resp = self.client.post(reverse('toggle-task-timer', args=[overdue_task.id]))
        self.assertEqual(pause_resp.status_code, 200)
        pause_data = pause_resp.json()
        self.assertFalse(pause_data['is_running'])
        self.assertGreaterEqual(pause_data['total_time_spent'], 125)
        self.assertTrue(
            TaskActivityLog.objects.filter(
                task=overdue_task,
                action_type=TaskActivityLog.ACTION_TIME_LOGGED,
            ).exists()
        )

        # Subtask add & toggle via AJAX + audit log entries
        add_resp = self.client.post(
            reverse('add-subtask', args=[overdue_task.id]),
            {'title': 'Verify database index'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(add_resp.status_code, 201)
        sub_id = add_resp.json()['id']
        self.assertEqual(add_resp.json()['progress_pct'], 0)

        toggle_resp = self.client.post(
            reverse('toggle-subtask', args=[sub_id]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(toggle_resp.status_code, 200)
        self.assertTrue(toggle_resp.json()['is_completed'])
        self.assertEqual(toggle_resp.json()['progress_pct'], 100)

        # Observer cannot toggle timer or subtasks
        observer_group, _ = Group.objects.get_or_create(name='Observer')
        observer = User.objects.create_user(
            username='obs_perf', password='Password123!', email='obs_perf@example.com'
        )
        observer.groups.set([observer_group])
        self.project.members.add(observer)
        self.client.force_login(observer)
        self.assertEqual(self.client.post(reverse('toggle-task-timer', args=[overdue_task.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('toggle-subtask', args=[sub_id])).status_code, 403)

        # Task Detail renders Subtasks & Activity timeline
        self.client.force_login(self.assigned_emp)
        detail_resp = self.client.get(reverse('task-details', args=[overdue_task.id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, '1/1 Subtasks - 100%')
        self.assertContains(detail_resp, 'ACTIVITY &amp; AUDIT HISTORY')
        self.assertContains(detail_resp, 'Verify database index')

    def test_idor_prevention_and_secure_asset_upload_validation(self):
        sub = SubTask.objects.create(task=self.task, title='Protected Step')

        # Unassigned employee blocked from timer, subtasks, update, and delete endpoints
        self.client.force_login(self.other_emp)
        self.assertEqual(self.client.get(reverse('task-details', args=[self.task.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('toggle-task-timer', args=[self.task.id])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('add-subtask', args=[self.task.id]), {'title': 'Hack'}).status_code,
            403,
        )
        self.assertEqual(self.client.post(reverse('toggle-subtask', args=[sub.id])).status_code, 403)

        # Out-of-scope manager blocked from other manager's project & tasks
        other_manager = User.objects.create_user(
            username='other_mgr_sec', password='Password123!', email='othermgr@example.com'
        )
        other_manager.groups.add(self.manager_group)
        private_proj = Project.objects.create(
            name='Private Project', start_date=date(2026, 1, 1), manager=self.manager
        )
        private_task = Task.objects.create(
            project=private_proj,
            title='Private Task',
            description='Scoped',
            due_date=date(2026, 12, 31),
        )
        private_sub = SubTask.objects.create(task=private_task, title='Private Subtask')

        self.client.force_login(other_manager)
        self.assertEqual(self.client.get(reverse('project-detail', args=[private_proj.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse('update-project', args=[private_proj.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('delete-project', args=[private_proj.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse('update-task', args=[private_task.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('delete-task', args=[private_task.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('toggle-task-timer', args=[private_task.id])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('add-subtask', args=[private_task.id]), {'title': 'Intrude'}).status_code,
            403,
        )
        self.assertEqual(self.client.post(reverse('toggle-subtask', args=[private_sub.id])).status_code, 403)

        # Asset upload validation: reject unsafe extension & oversized (>5MB) file
        bad_ext = SimpleUploadedFile('malware.exe', b'MZ...', content_type='application/octet-stream')
        bad_form = TaskDetailModelForm(
            data={'priority': TaskDetails.LOW, 'notes': 'bad'},
            files={'asset': bad_ext},
        )
        self.assertFalse(bad_form.is_valid())
        self.assertIn('asset', bad_form.errors)

        oversized = SimpleUploadedFile(
            'huge.pdf',
            b'%PDF-' + (b'0' * (5 * 1024 * 1024 + 10)),
            content_type='application/pdf',
        )
        big_form = TaskDetailModelForm(
            data={'priority': TaskDetails.LOW, 'notes': 'too big'},
            files={'asset': oversized},
        )
        self.assertFalse(big_form.is_valid())
        self.assertIn('asset', big_form.errors)

        valid_pdf = SimpleUploadedFile('spec.pdf', b'%PDF-1.4\n%ok', content_type='application/pdf')
        ok_form = TaskDetailModelForm(
            data={'priority': TaskDetails.HIGH, 'notes': 'valid spec'},
            files={'asset': valid_pdf},
        )
        self.assertTrue(ok_form.is_valid())
