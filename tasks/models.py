import os
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.utils import timezone


ALLOWED_ASSET_EXTENSIONS = ['pdf', 'png', 'jpg', 'jpeg', 'docx', 'xlsx', 'zip']
MAX_ASSET_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


def validate_task_asset_size(file_obj):
    if file_obj and getattr(file_obj, 'size', 0) > MAX_ASSET_FILE_SIZE_BYTES:
        raise ValidationError("Asset file size must not exceed 5 MB.")


def format_duration(seconds):
    """Format an integer number of seconds as a compact human-readable duration."""
    seconds = max(0, int(seconds or 0))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m"
    return f"{secs}s"


class Task(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'PENDING'),
        ('IN_PROGRESS', 'IN_PROGRESS'),
        ('COMPLETED', 'COMPLETED'),
    ]
    project = models.ForeignKey(
        "Project",
        on_delete=models.CASCADE,
        default=1,
    )
    assigned_to = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='tasks')
    title = models.CharField(max_length=250)
    description = models.TextField()
    due_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    total_time_spent = models.PositiveIntegerField(default=0)
    timer_started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    update_at = models.DateTimeField(auto_now=True)

    @property
    def is_overdue(self):
        return bool(
            self.due_date
            and self.due_date < timezone.localdate()
            and self.status != 'COMPLETED'
        )

    @property
    def formatted_time_spent(self):
        return format_duration(self.total_time_spent)

    @property
    def subtask_summary(self):
        # Iterate self.subtasks.all() so prefetched subtasks are reused with 0 extra SQL queries.
        items = list(self.subtasks.all())
        total = len(items)
        completed = sum(1 for item in items if item.is_completed)
        pct = round((completed / total) * 100) if total else 0
        return {
            'total': total,
            'completed': completed,
            'progress_pct': pct,
        }

    def __str__(self):
        return self.title


class TaskDetails(models.Model):
    HIGH = 'H'
    MEDIUM = 'M'
    LOW = 'L'
    PRIORITY_OPTIONS = (
        (HIGH, 'High'),
        (MEDIUM, 'Medium'),
        (LOW, 'Low'),
    )
    task = models.OneToOneField(Task, on_delete=models.CASCADE, related_name='details')
    asset = models.FileField(
        upload_to='tasks_asset',
        blank=True,
        null=True,
        default="tasks_asset/default.jpg",
        validators=[
            FileExtensionValidator(allowed_extensions=ALLOWED_ASSET_EXTENSIONS),
            validate_task_asset_size,
        ],
    )
    priority = models.CharField(max_length=1, choices=PRIORITY_OPTIONS, default=LOW)
    notes = models.TextField(blank=True, null=True)

    @property
    def is_image_asset(self):
        if not self.asset or not self.asset.name:
            return False
        ext = os.path.splitext(self.asset.name)[1].lower()
        return ext in {'.png', '.jpg', '.jpeg'}

    def __str__(self):
        return f"Details for Task: {self.task.title}"


class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='task_comments',
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Comment by {self.author} on {self.task.title}"


class Project(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    start_date = models.DateField()
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_projects',
    )
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='assigned_projects',
    )

    def __str__(self):
        return self.name


class SubTask(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='subtasks')
    title = models.CharField(max_length=200)
    is_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f"{self.title} ({'Done' if self.is_completed else 'Open'})"


class TaskActivityLog(models.Model):
    ACTION_CREATED = 'CREATED'
    ACTION_STATUS_CHANGED = 'STATUS_CHANGED'
    ACTION_DEADLINE_UPDATED = 'DEADLINE_UPDATED'
    ACTION_ASSIGNEES_CHANGED = 'ASSIGNEES_CHANGED'
    ACTION_SUBTASK_ADDED = 'SUBTASK_ADDED'
    ACTION_SUBTASK_COMPLETED = 'SUBTASK_COMPLETED'
    ACTION_SUBTASK_REOPENED = 'SUBTASK_REOPENED'
    ACTION_TIME_LOGGED = 'TIME_LOGGED'
    ACTION_OVERDUE_ESCALATED = 'OVERDUE_ESCALATED'
    ACTION_UPDATED = 'UPDATED'

    ACTION_CHOICES = [
        (ACTION_CREATED, 'Task Created'),
        (ACTION_STATUS_CHANGED, 'Status Changed'),
        (ACTION_DEADLINE_UPDATED, 'Deadline Updated'),
        (ACTION_ASSIGNEES_CHANGED, 'Assignees Changed'),
        (ACTION_SUBTASK_ADDED, 'Subtask Added'),
        (ACTION_SUBTASK_COMPLETED, 'Subtask Completed'),
        (ACTION_SUBTASK_REOPENED, 'Subtask Reopened'),
        (ACTION_TIME_LOGGED, 'Time Logged'),
        (ACTION_OVERDUE_ESCALATED, 'Overdue Escalation'),
        (ACTION_UPDATED, 'Task Updated'),
    ]

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='activity_logs')
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='task_activities',
    )
    action_type = models.CharField(max_length=32, choices=ACTION_CHOICES)
    description = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp', '-id']

    def __str__(self):
        return f"[{self.action_type}] {self.task.title}"
