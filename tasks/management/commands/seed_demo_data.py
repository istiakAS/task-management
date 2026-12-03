from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.test import override_settings
from django.utils import timezone

from tasks.models import Project, Task, TaskDetails

User = get_user_model()


class Command(BaseCommand):
    help = 'Seed realistic demo projects, tasks, and task details idempotently.'

    def handle(self, *args, **options):
        today = timezone.localdate()

        istiak = (
            User.objects.filter(
                Q(username__iexact='istiak_ahmmed')
                | Q(first_name__iexact='istiak')
                | Q(is_superuser=True)
            )
            .order_by('id')
            .first()
        )
        sakib = (
            User.objects.filter(
                Q(username__iexact='Sakib')
                | Q(first_name__iexact='Sakib')
            )
            .order_by('id')
            .first()
        )

        members = [u for u in (istiak, sakib) if u is not None]
        if not members:
            members = list(User.objects.order_by('id')[:2])
        manager_user = istiak or (members[0] if members else None)

        project_specs = [
            {
                'name': 'TaskMaster SaaS Core',
                'description': 'Active — Multi-tenant role permissions, Bento analytics, and core sprint orchestration.',
                'start_date': today - timedelta(days=30),
            },
            {
                'name': 'E-Commerce API & Payment Integration',
                'description': 'Active — RESTful checkout endpoints, webhook signature verification, and payment gateway flows.',
                'start_date': today - timedelta(days=20),
            },
            {
                'name': 'Mobile App UI/UX Redesign',
                'description': 'In Progress — Dark cosmic glassmorphic mobile components, onboarding, and task views.',
                'start_date': today - timedelta(days=14),
            },
            {
                'name': 'Cloud Infrastructure & CI/CD Migration',
                'description': 'Planning — Containerized deployment pipeline, automated test gates, and zero-downtime DB migration.',
                'start_date': today - timedelta(days=5),
            },
            {
                'name': 'Q1 Marketing & Analytics Portal',
                'description': 'Completed — Attribution tracking, campaign conversion funnels, and executive milestone exports.',
                'start_date': today - timedelta(days=60),
            },
        ]

        projects_by_name = {}
        projects_created = 0
        for spec in project_specs:
            project, created = Project.objects.get_or_create(
                name=spec['name'],
                defaults={
                    'description': spec['description'],
                    'start_date': spec['start_date'],
                    'manager': manager_user,
                },
            )
            if created:
                projects_created += 1
            elif project.manager is None and manager_user is not None:
                project.manager = manager_user
                project.save(update_fields=['manager'])

            if members:
                project.members.add(*members)
            projects_by_name[project.name] = project

        both_assignees = members
        sakib_only = [sakib] if sakib else members[:1]
        istiak_only = [istiak] if istiak else members[:1]

        task_specs = [
            {
                'project': 'TaskMaster SaaS Core',
                'title': 'Finalize RBAC Audit & 403 Guardrails',
                'description': 'Verify all view mixins and role template filters prevent unauthorized mutations across all 5 roles.',
                'due_date': today,
                'status': 'IN_PROGRESS',
                'priority': TaskDetails.HIGH,
                'notes': 'Focus on Team Lead project scoping and Observer read-only enforcement.',
                'assignees': both_assignees,
            },
            {
                'project': 'TaskMaster SaaS Core',
                'title': 'Build Bento Status Breakdown Filters',
                'description': 'Wire interactive KPI cards to filter task queues cleanly with instant state updates.',
                'due_date': today - timedelta(days=3),
                'status': 'COMPLETED',
                'priority': TaskDetails.MEDIUM,
                'notes': 'Verified across Employee, Manager, and Admin dashboards.',
                'assignees': istiak_only,
            },
            {
                'project': 'TaskMaster SaaS Core',
                'title': 'Add Task Activity Export Endpoint',
                'description': 'Allow Managers and Admins to export sprint status summaries for weekly reviews.',
                'due_date': today + timedelta(days=5),
                'status': 'PENDING',
                'priority': TaskDetails.LOW,
                'notes': 'Include overdue count and project completion percentages.',
                'assignees': sakib_only,
            },
            {
                'project': 'E-Commerce API & Payment Integration',
                'title': 'Implement Payment Webhook Signature Check',
                'description': 'Validate HMAC headers on incoming payment confirmation callbacks before updating order state.',
                'due_date': today - timedelta(days=2),
                'status': 'IN_PROGRESS',
                'priority': TaskDetails.HIGH,
                'notes': 'Currently blocked on staging webhook secret rotation.',
                'assignees': sakib_only,
            },
            {
                'project': 'E-Commerce API & Payment Integration',
                'title': 'Optimize Checkout Cart QuerySet',
                'description': 'Eliminate N+1 queries on order line items using select_related and prefetch_related.',
                'due_date': today + timedelta(days=3),
                'status': 'PENDING',
                'priority': TaskDetails.MEDIUM,
                'notes': 'Target sub-50ms DB execution for 20-item carts.',
                'assignees': both_assignees,
            },
            {
                'project': 'E-Commerce API & Payment Integration',
                'title': 'Configure Refund & Partial Capture Tests',
                'description': 'Add automated unit tests covering full refunds, partial captures, and idempotency keys.',
                'due_date': today - timedelta(days=5),
                'status': 'COMPLETED',
                'priority': TaskDetails.HIGH,
                'notes': 'All edge cases passing in sandbox.',
                'assignees': sakib_only,
            },
            {
                'project': 'Mobile App UI/UX Redesign',
                'title': 'Design Dark Glass Task Detail Sheet',
                'description': 'Polish mobile spacing, priority pills, and comment thread readability on small viewports.',
                'due_date': today,
                'status': 'IN_PROGRESS',
                'priority': TaskDetails.MEDIUM,
                'notes': 'Align color tokens with cosmic mesh theme.',
                'assignees': sakib_only,
            },
            {
                'project': 'Mobile App UI/UX Redesign',
                'title': 'Refactor Responsive Navigation Drawer',
                'description': 'Ensure mobile hamburger menu hides unauthorized admin and project creation links.',
                'due_date': today + timedelta(days=6),
                'status': 'PENDING',
                'priority': TaskDetails.LOW,
                'notes': 'Test across 375px and 768px breakpoints.',
                'assignees': istiak_only,
            },
            {
                'project': 'Cloud Infrastructure & CI/CD Migration',
                'title': 'Write Production Dockerfile & Gunicorn Config',
                'description': 'Package Django app with multi-stage Tailwind CSS build and non-root Gunicorn worker.',
                'due_date': today - timedelta(days=1),
                'status': 'PENDING',
                'priority': TaskDetails.HIGH,
                'notes': 'Waiting on final environment variable checklist.',
                'assignees': istiak_only,
            },
            {
                'project': 'Cloud Infrastructure & CI/CD Migration',
                'title': 'Set Up GitHub Actions CI Test Pipeline',
                'description': 'Run Django system checks, migration drift checks, and test suite on every pull request.',
                'due_date': today + timedelta(days=8),
                'status': 'IN_PROGRESS',
                'priority': TaskDetails.MEDIUM,
                'notes': 'Cache pip dependencies to keep CI runs under 45 seconds.',
                'assignees': both_assignees,
            },
            {
                'project': 'Q1 Marketing & Analytics Portal',
                'title': 'Launch Campaign Attribution Dashboard',
                'description': 'Deploy real-time UTM source breakdown and weekly conversion metrics for marketing leads.',
                'due_date': today - timedelta(days=14),
                'status': 'COMPLETED',
                'priority': TaskDetails.MEDIUM,
                'notes': 'Signed off by marketing stakeholders.',
                'assignees': both_assignees,
            },
            {
                'project': 'Q1 Marketing & Analytics Portal',
                'title': 'Archive Q1 Stakeholder Report PDFs',
                'description': 'Generate and verify quarterly performance snapshots for executive review.',
                'due_date': today - timedelta(days=10),
                'status': 'COMPLETED',
                'priority': TaskDetails.LOW,
                'notes': 'Archived in project deliverables folder.',
                'assignees': sakib_only,
            },
        ]

        tasks_created = 0
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.dummy.EmailBackend'):
            for spec in task_specs:
                project = projects_by_name[spec['project']]
                task, created = Task.objects.get_or_create(
                    project=project,
                    title=spec['title'],
                    defaults={
                        'description': spec['description'],
                        'due_date': spec['due_date'],
                        'status': spec['status'],
                    },
                )
                if created:
                    tasks_created += 1
                    if spec['assignees']:
                        task.assigned_to.set(spec['assignees'])

                TaskDetails.objects.get_or_create(
                    task=task,
                    defaults={
                        'priority': spec['priority'],
                        'notes': spec['notes'],
                    },
                )

        self.stdout.write(
            self.style.SUCCESS(
                f'Demo data seeded: {projects_created} project(s) created, {tasks_created} task(s) created '
                f'(Total projects: {Project.objects.count()}, Total tasks: {Task.objects.count()}).'
            )
        )
