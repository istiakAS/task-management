import logging
from django.db.models.signals import post_delete, m2m_changed
from django.dispatch import receiver
from django.core.mail import send_mail
from django.conf import settings
from .models import Task

logger = logging.getLogger(__name__)


#signals

@receiver(m2m_changed, sender=Task.assigned_to.through)
def notify_employees_on_task_assignment(sender, instance, action, **kwargs):
    if action == "post_add":
        assigned_emails = [emp.email for emp in instance.assigned_to.all() if emp.email]
        if not assigned_emails:
            return
        try:
            send_mail(
                "New Task Assigned",
                f"You have been assigned a new task: {instance.title}",
                settings.EMAIL_HOST_USER,
                assigned_emails,
                fail_silently=True
            )
        except Exception as exc:
            logger.warning("Failed to send task assignment email: %s", exc)

@receiver(post_delete, sender=Task)
def delete_associate_details(sender, instance, **kwargs):
    details = getattr(instance, 'details', None)
    if details and details.pk:
        details.delete()