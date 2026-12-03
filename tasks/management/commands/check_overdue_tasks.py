from django.core.management.base import BaseCommand
from django.utils import timezone

from tasks.models import Task, TaskActivityLog


class Command(BaseCommand):
    help = "Flag overdue tasks and record automated escalation entries in TaskActivityLog."

    def handle(self, *args, **options):
        today = timezone.localdate()
        overdue_tasks = list(
            Task.objects.filter(due_date__lt=today)
            .exclude(status='COMPLETED')
            .select_related('project')
            .prefetch_related('assigned_to')
        )

        if not overdue_tasks:
            self.stdout.write(self.style.SUCCESS("No overdue tasks found."))
            return

        already_escalated_ids = set(
            TaskActivityLog.objects.filter(
                task__in=overdue_tasks,
                action_type=TaskActivityLog.ACTION_OVERDUE_ESCALATED,
                timestamp__date=today,
            ).values_list('task_id', flat=True)
        )

        new_logs = []
        for task in overdue_tasks:
            if task.id in already_escalated_ids:
                continue
            assignees = ", ".join(u.username for u in task.assigned_to.all()) or "Unassigned"
            new_logs.append(
                TaskActivityLog(
                    task=task,
                    actor=None,
                    action_type=TaskActivityLog.ACTION_OVERDUE_ESCALATED,
                    description=(
                        f"Overdue escalation: '{task.title}' in '{task.project.name}' "
                        f"missed deadline {task.due_date} (Assignees: {assignees})."
                    ),
                )
            )

        if new_logs:
            TaskActivityLog.objects.bulk_create(new_logs)

        self.stdout.write(
            self.style.SUCCESS(
                f"Checked {len(overdue_tasks)} overdue task(s); logged {len(new_logs)} new escalation(s)."
            )
        )
