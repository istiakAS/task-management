from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.utils import timezone

from tasks.models import TaskActivityLog
from users.roles import OBSERVER_GROUP_NAMES, get_primary_role

User = get_user_model()


def log_task_activity(task, actor, action_type, description):
    """Persist an audit log entry for a task mutation."""
    actor_obj = actor if (actor is not None and getattr(actor, 'is_authenticated', False)) else None
    return TaskActivityLog.objects.create(
        task=task,
        actor=actor_obj,
        action_type=action_type,
        description=description,
    )


def get_workload_annotated_users(today=None):
    """Return active assignable users annotated with active/overdue task counts in one query."""
    today = today or timezone.localdate()
    return (
        User.objects.filter(is_active=True)
        .exclude(groups__name__in=OBSERVER_GROUP_NAMES)
        .annotate(
            pending_count=Count('tasks', filter=Q(tasks__status='PENDING'), distinct=True),
            in_progress_count=Count('tasks', filter=Q(tasks__status='IN_PROGRESS'), distinct=True),
            overdue_count=Count(
                'tasks',
                filter=Q(tasks__due_date__lt=today) & ~Q(tasks__status='COMPLETED'),
                distinct=True,
            ),
        )
        .prefetch_related('groups')
        .distinct()
        .order_by('username')
    )


def get_team_workload_summary(today=None):
    """Build workload & bottleneck metrics per assignable team member without N+1 queries."""
    users = list(get_workload_annotated_users(today=today))
    for member in users:
        active_count = (member.pending_count or 0) + (member.in_progress_count or 0)
        overdue_count = member.overdue_count or 0
        member.active_task_count = active_count
        member.is_overloaded = active_count > 5 or overdue_count >= 2
        member.capacity_pct = min(round((active_count / 6) * 100), 100) if active_count else 0
        member.role_label = get_primary_role(member)
    users.sort(
        key=lambda m: (
            -int(m.is_overloaded),
            -m.overdue_count,
            -m.active_task_count,
            m.username.lower(),
        )
    )
    return users
