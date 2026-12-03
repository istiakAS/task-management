import logging
from django.dispatch import receiver
from django.db.models.signals import post_save, m2m_changed
from django.contrib.auth.models import Group
from django.contrib.auth.tokens import default_token_generator
from django.conf import settings
from django.core.mail import send_mail
from django.contrib.auth import get_user_model
from users.roles import invalidate_user_role_cache

User = get_user_model()
logger = logging.getLogger(__name__)

@receiver(post_save, sender=User)
def send_activation_email(sender, instance, created, **kwargs):
    if created and instance.email:
        # Send activation email logic here
        token = default_token_generator.make_token(instance)
        activation_url = f"{settings.FRONTEND_URL}/users/activate/{instance.id}/{token}/"

        subject = "Activate your account"
        message = f"Hi {instance.username},\n\nPlease activate your account by clicking the link below:\n{activation_url}\n\nThank you!"
        recipient_list = [instance.email]

        try:
            send_mail(
                subject,
                message,
                settings.EMAIL_HOST_USER,
                recipient_list,
                fail_silently=True,
            )
        except Exception as exc:
            logger.warning("Failed to send activation email to %s: %s", instance.email, exc)

@receiver(post_save, sender=User)
def assign_role(sender, instance, created, **kwargs):
    if created:
        employee_group, _ = Group.objects.get_or_create(name='Employee')
        instance.groups.add(employee_group)


@receiver(m2m_changed, sender=User.groups.through)
def clear_user_role_cache_on_group_change(sender, instance, action, **kwargs):
    if action in ('post_add', 'post_remove', 'post_clear') and isinstance(instance, User):
        invalidate_user_role_cache(instance)

"""
@receiver(post_save, sender=User)
def create_or_update_profile(sender, instance, created, **kwags):
    if created:
        UserProfile.objects.create(user=instance)
"""