from datetime import timedelta
from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def humanized_date(value):
    if value:
        if timezone.is_naive(value):
            value = timezone.make_aware(value, timezone.get_current_timezone())
        value = timezone.localtime(value)
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        if value.date() == today:
            return f"Today at {value.strftime('%I:%M %p')}"
        if value.date() == yesterday:
            return f"Yesterday at {value.strftime('%I:%M %p')}"
        return f"{value.date().strftime('%B %d')}, {value.strftime('%I:%M %p')}"
    return "No login record available"